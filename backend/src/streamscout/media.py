"""Conservative media acquisition and MP4 export for public VODs."""

import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from streamscout.errors import ScoutError
from streamscout.sources.safe_proxy import guarded_child_env, guarded_proxy


@dataclass(frozen=True)
class AcquiredSection:
    path: Path
    source_start_ms: int
    source_end_ms: int
    local_origin_ms: int = 0
    mapping_basis: str = "ffmpeg_section_seek"
    retrieval_end_ms: int | None = None
    file_observation: "FileObservation | None" = None


@dataclass(frozen=True)
class FileObservation:
    elapsed_ms: int
    first_growth_ms: int | None
    growth_window_ms: int | None
    peak_temp_bytes: int


FFMPEG_HTTP_RECONNECT = (
    "ffmpeg_i:-protocol_whitelist https,http,tcp,tls,crypto,httpproxy "
    "-rw_timeout 30000000 -reconnect 1 -reconnect_streamed 1 "
    "-reconnect_on_network_error 1 -reconnect_on_http_error 429,500,502,503,504 "
    "-reconnect_delay_max 5 -reconnect_max_retries 3 -reconnect_delay_total_max 15"
)
ACQUISITION_TAIL_CONTEXT_MS = 2_000
DISK_RESERVE_BYTES = 2 * 1024**3
ENCODER_PROFILES = {"faster": ("faster", "18"), "standard": ("fast", "20")}


def classify_retrieval_failure(log: bytes, fallback_code: str) -> ScoutError:
    """Map bounded FFmpeg output to safe errors without exposing signed URLs."""
    tail = log[-131_072:]
    status = re.search(rb"(?:HTTP error|Server returned|HTTP/1\.[01])\s+([45]\d\d)\b",
                       tail, re.IGNORECASE)
    if status:
        code = int(status.group(1))
        if code == 429:
            return ScoutError("SOURCE_RATE_LIMITED", "The source is rate limiting media requests.", 429)
        if code in {401, 403}:
            return ScoutError("SOURCE_UNAVAILABLE", "The source denied access to this media range.")
        if code in {404, 410}:
            return ScoutError("RANGE_UNSUPPORTED", "A required media fragment is unavailable.")
        if code >= 500:
            return ScoutError("SOURCE_SERVER_ERROR", "The source server interrupted media retrieval.", 503)
    if re.search(rb"(?:connection reset|connection timed out|timed out|TLS error)",
                 tail, re.IGNORECASE):
        return ScoutError("NETWORK_TIMEOUT", "The media connection was interrupted.", 504)
    if b"Invalid data found when processing input" in tail:
        return ScoutError("RANGE_UNSUPPORTED", "The selected media range is invalid or corrupt.")
    return ScoutError(fallback_code, "The selected media operation failed.")


def matching_file_bytes(target: Path) -> int:
    total = 0
    for file in target.parent.glob(target.stem + "*"):
        try:
            if file.is_file():
                total += file.stat().st_size
        except FileNotFoundError:
            continue
    return total


def ensure_disk_reserve(path: Path, additional_bytes: int = 0) -> None:
    """Stop media work before it consumes the local 2 GiB safety reserve."""
    try:
        free = shutil.disk_usage(path).free
    except OSError as exc:
        raise ScoutError("WRITE_FAILED", "Available storage could not be checked.", 503) from exc
    if free < DISK_RESERVE_BYTES + additional_bytes:
        raise ScoutError("INSUFFICIENT_STORAGE",
                         "Free space is below the estimated export peak plus the 2 GiB reserve.", 507)


def estimated_export_bytes(duration_ms: int, height: int) -> int:
    """Conservative planning allowance per compressed or normalized copy."""
    if height <= 480:
        bits_per_second = 5_000_000
    elif height <= 720:
        bits_per_second = 10_000_000
    elif height <= 1080:
        bits_per_second = 20_000_000
    elif height <= 1440:
        bits_per_second = 35_000_000
    elif height <= 2160:
        bits_per_second = 60_000_000
    else:
        bits_per_second = 100_000_000
    return math.ceil(duration_ms * bits_per_second / 8000 * 1.25)


def export_capacity(work: Path, output_root: Path, duration_ms: int, height: int) -> dict:
    """Report the same conservative volume allowance enforced by export_one."""
    copy_bytes = estimated_export_bytes(duration_ms, height)
    same_volume = work.resolve().anchor.lower() == output_root.resolve().anchor.lower()
    try:
        work_free = shutil.disk_usage(work).free
        output_free = work_free if same_volume else shutil.disk_usage(output_root).free
    except OSError as exc:
        raise ScoutError("WRITE_FAILED", "Available storage could not be checked.", 503) from exc
    work_required = DISK_RESERVE_BYTES + copy_bytes * (2 if same_volume else 1)
    output_required = work_required if same_volume else DISK_RESERVE_BYTES + copy_bytes
    return {"estimated_copy_bytes": copy_bytes, "work_free_bytes": work_free,
            "work_required_bytes": work_required, "output_free_bytes": output_free,
            "output_required_bytes": output_required,
            "enough_space": work_free >= work_required and output_free >= output_required}


def find_media_tools() -> None:
    """Expose user-scope winget binaries to child processes after a fresh install."""
    local_bin = Path(__file__).resolve().parents[3] / ".tools" / "bin"
    directories = [str(local_bin)] if local_bin.is_dir() else []
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if root.is_dir():
        for pattern in ("Gyan.FFmpeg_*/ffmpeg-*/bin", "DenoLand.Deno_*"):
            for directory in root.glob(pattern):
                directories.insert(0, str(directory))
    if directories:
        path_entries = directories + os.environ.get("PATH", "").split(os.pathsep)
        unique = {}
        for entry in path_entries:
            unique.setdefault(os.path.normcase(entry), entry)
        os.environ["PATH"] = os.pathsep.join(unique.values())


def controlled_ytdlp_args() -> list[str]:
    """Ignore ambient configuration/plugins and enable only a known Deno binary."""
    find_media_tools()
    flags = ["--ignore-config", "--no-plugin-dirs", "--no-remote-components",
             "--no-js-runtimes"]
    deno = shutil.which("deno")
    if not deno:
        return flags
    path = Path(deno)
    if os.name == "nt":
        local_bin = Path(__file__).resolve().parents[3] / ".tools" / "bin"
        package_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        allowed = {local_bin.resolve(strict=False)}
        if package_root.is_dir():
            allowed.update(folder.resolve(strict=False) for folder in
                           package_root.glob("DenoLand.Deno_*"))
        try:
            if path.is_symlink() or path.is_junction() or path.resolve(strict=True).parent not in allowed:
                return flags
        except OSError:
            return flags
    flags += ["--js-runtimes", f"deno:{path}"]
    return flags


def require_tools() -> tuple[str, str]:
    find_media_tools()
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise ScoutError("DEPENDENCY_MISSING", "Install FFmpeg and ffprobe to process media.", 503)
    if os.name == "nt":
        project_bin = Path(__file__).resolve().parents[3] / ".tools" / "bin"
        package_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        allowed = {project_bin.resolve(strict=False)}
        if package_root.is_dir():
            allowed.update(folder.resolve(strict=False) for folder in
                           package_root.glob("Gyan.FFmpeg_*/ffmpeg-*/bin"))
        try:
            for binary in (ffmpeg, ffprobe):
                path = Path(binary)
                if (path.is_symlink() or path.is_junction() or
                        path.resolve(strict=True).parent not in allowed):
                    raise ScoutError("DEPENDENCY_MISSING",
                                     "Use the bundled or supported WinGet FFmpeg tools.", 503)
        except OSError as exc:
            raise ScoutError("DEPENDENCY_MISSING",
                             "FFmpeg or ffprobe is no longer available.", 503) from exc
    return ffmpeg, ffprobe


def run(args: list[str], timeout: int, error_code: str = "SOURCE_UNAVAILABLE", cancel=None) -> None:
    from streamscout.sources.metadata import run_bounded_metadata
    try:
        returncode, _, _ = run_bounded_metadata(args, timeout=timeout, output_limit=0,
                                                **({"cancel": cancel} if cancel is not None else {}))
    except ScoutError as exc:
        if exc.code == "SOURCE_UNAVAILABLE":
            raise ScoutError(error_code, "The selected media operation failed.") from exc
        raise
    if returncode:
        # Never include stderr: extractor output may contain signed URLs.
        raise ScoutError(error_code, "The selected media operation failed.")


def run_with_output_watch(args: list[str], timeout: int, target: Path,
                          error_code: str, idle_seconds: int = 90,
                          progress=None, max_bytes: int | None = None,
                          cancel=None) -> FileObservation:
    """Bound child output and stop a retrieval that stalls or exhausts scratch."""
    started = last_growth = time.monotonic()
    last_bytes = 0
    last_report = started
    last_report_bytes = 0
    last_storage_check = started
    first_growth_at = None
    last_growth_at = None
    peak_temp_bytes = 0
    log_tail = bytearray()
    log_exceeded = threading.Event()
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               env=guarded_child_env(args))

    def drain_output() -> None:
        assert process.stdout is not None
        total = 0
        while chunk := process.stdout.read(65_536):
            total += len(chunk)
            log_tail.extend(chunk)
            if len(log_tail) > 131_072:
                del log_tail[:-131_072]
            if total > 4_000_000:
                log_exceeded.set()

    reader = threading.Thread(target=drain_output, daemon=True)
    reader.start()
    try:
        while process.poll() is None:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "Media retrieval was cancelled.")
            if log_exceeded.is_set():
                raise ScoutError("SOURCE_UNAVAILABLE", "The source emitted excessive tool output.")
            now = time.monotonic()
            current_bytes = matching_file_bytes(target)
            peak_temp_bytes = max(peak_temp_bytes, current_bytes)
            if max_bytes is not None and current_bytes > max_bytes:
                raise ScoutError("SCRATCH_LIMIT",
                                     "Media retrieval exceeded its temporary storage limit.", 507)
            if current_bytes > last_bytes:
                if first_growth_at is None:
                    first_growth_at = now
                last_growth_at = now
                last_bytes = current_bytes
                last_growth = now
            if progress and now - last_report >= 1:
                elapsed = max(now - last_report, 0.001)
                progress({"stage": "downloading", "downloaded_bytes": current_bytes,
                          "speed_bps": round(max(0, current_bytes - last_report_bytes) / elapsed)})
                last_report = now
                last_report_bytes = current_bytes
            if now - started > timeout or now - last_growth > idle_seconds:
                raise ScoutError("NETWORK_TIMEOUT", "The selected media stopped downloading.", 504)
            if now - last_storage_check >= 5:
                ensure_disk_reserve(target.parent)
                last_storage_check = now
            if cancel is not None:
                cancel.wait(1)
            else:
                time.sleep(1)
        reader.join(timeout=5)
        if reader.is_alive() or log_exceeded.is_set():
            raise ScoutError("SOURCE_UNAVAILABLE", "The source emitted excessive tool output.")
        if process.returncode:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "Media retrieval was cancelled.")
            raise classify_retrieval_failure(bytes(log_tail), error_code)
        finished_at = time.monotonic()
        final_bytes = matching_file_bytes(target)
        peak_temp_bytes = max(peak_temp_bytes, final_bytes)
        if max_bytes is not None and final_bytes > max_bytes:
            raise ScoutError("SCRATCH_LIMIT",
                             "Media retrieval exceeded its temporary storage limit.", 507)
        if final_bytes > last_bytes:
            if first_growth_at is None:
                first_growth_at = finished_at
            last_growth_at = finished_at
        return FileObservation(
            elapsed_ms=round((finished_at - started) * 1000),
            first_growth_ms=(round((first_growth_at - started) * 1000)
                             if first_growth_at is not None else None),
            growth_window_ms=(round((last_growth_at - first_growth_at) * 1000)
                              if first_growth_at is not None else None),
            peak_temp_bytes=peak_temp_bytes,
        )
    finally:
        if process.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if process.stdout is not None:
            process.stdout.close()
        reader.join(timeout=5)


def run_ffmpeg_with_progress(args: list[str], duration_ms: int, timeout: int,
                             error_code: str, progress=None,
                             reserve_path: Path | None = None,
                             output_path: Path | None = None,
                             output_limit: int | None = None, cancel=None) -> None:
    """Run FFmpeg and report encoded media time without exposing stderr."""
    started = time.monotonic()
    lines: queue.Queue[str | None] = queue.Queue(maxsize=128)
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, bufsize=1)

    def offer(line: str | None) -> None:
        try:
            lines.put_nowait(line)
        except queue.Full:
            try:
                lines.get_nowait()
            except queue.Empty:
                pass
            lines.put_nowait(line)

    def forward_lines() -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                offer(line.rstrip("\r\n"))
        finally:
            offer(None)

    threading.Thread(target=forward_lines, daemon=True).start()
    values: dict[str, str] = {}
    stream_closed = False
    last_storage_check = started
    try:
        while process.poll() is None or not stream_closed:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "MP4 encoding was cancelled.")
            now = time.monotonic()
            if now - started > timeout:
                raise ScoutError("ENCODE_TIMEOUT", "MP4 encoding timed out.", 504)
            if output_path is not None and output_limit is not None:
                try:
                    written = output_path.stat().st_size
                except FileNotFoundError:
                    written = 0
                if written > output_limit:
                    raise ScoutError("INSUFFICIENT_STORAGE",
                                     "The MP4 exceeded its estimated storage allowance.", 507)
            if reserve_path is not None and now - last_storage_check >= 5:
                ensure_disk_reserve(reserve_path)
                last_storage_check = now
            try:
                line = lines.get(timeout=0.25)
            except queue.Empty:
                continue
            if line is None:
                stream_closed = True
                continue
            key, separator, value = line.partition("=")
            if not separator:
                continue
            values[key] = value
            if key == "progress":
                try:
                    encoded_ms = int(values.get("out_time_us", values.get("out_time_ms", "0"))) // 1000
                except ValueError:
                    encoded_ms = 0
                if progress:
                    progress({
                        "stage": "encoding",
                        "encoded_ms": min(max(0, encoded_ms), duration_ms),
                        "duration_ms": duration_ms,
                        "percent": min(99, max(0, round(encoded_ms * 100 / max(duration_ms, 1)))),
                        "speed": values.get("speed"),
                    })
                values = {}
        process.wait(timeout=5)
        if cancel is not None and cancel.is_set():
            raise ScoutError("CANCELLED", "MP4 encoding was cancelled.")
        if process.returncode:
            raise ScoutError(error_code, "The selected media operation failed.")
    finally:
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


def probe(path: Path, cancel=None) -> dict:
    _, ffprobe = require_tools()
    from streamscout.sources.metadata import run_bounded_metadata

    try:
        returncode, output, _ = run_bounded_metadata(
            [ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
             "-show_format", "-show_streams", "-of", "json", str(path)],
            timeout=30, output_limit=4_000_000,
            **({"cancel": cancel} if cancel is not None else {}))
    except ScoutError as exc:
        if exc.code == "CANCELLED":
            raise
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The output probe exceeded its limits.") from exc
    if returncode:
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The output could not be probed.")
    try:
        return json.loads(output)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The output probe returned invalid data.") from exc


def source_frame_rate(video: dict) -> Fraction:
    """Choose the source nominal rate, or the disclosed 30 fps fallback."""
    try:
        rate = Fraction(str(video.get("r_frame_rate", "0/0")))
        if 1 <= rate <= 240:
            return rate
    except (ValueError, ZeroDivisionError):
        pass
    return Fraction(30, 1)


def validate_acquired_span(details: dict, expected_duration_ms: int) -> None:
    """Avoid encoding a range whose measured video span is already too short."""
    video = next((s for s in details.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise ScoutError("FORMAT_UNAVAILABLE", "The selected source has no video stream.")
    for stream in details.get("streams", []):
        if stream.get("codec_type") not in {"video", "audio"}:
            continue
        try:
            first = float(stream["start_time"])
        except (KeyError, TypeError, ValueError):
            continue
        tolerance = max(0.100, float(1 / source_frame_rate(video))) if stream is video else 0.100
        if not math.isfinite(first) or first > tolerance:
            raise ScoutError("RANGE_UNSUPPORTED",
                             f"The retrieved {stream['codec_type']} starts too late for the selected range.")
    for stream in details.get("streams", []):
        if stream.get("codec_type") not in {"video", "audio"}:
            continue
        measured = stream.get("duration")
        if measured is None and stream is video:
            measured = details.get("format", {}).get("duration")
        if measured is None:
            continue  # Some transport containers do not publish a usable duration.
        try:
            seconds = float(measured)
        except (TypeError, ValueError) as exc:
            raise ScoutError("RANGE_UNSUPPORTED", "The retrieved media duration is invalid.") from exc
        expected_seconds = expected_duration_ms / 1000
        if not math.isfinite(seconds) or seconds < expected_seconds - 0.250:
            raise ScoutError("RANGE_UNSUPPORTED",
                             f"The retrieved {stream['codec_type']} covers {seconds:.3f}s; "
                             f"the selected range needs {expected_seconds:.3f}s.")


def validate_output(details: dict, expected_duration_ms: int, source_has_audio: bool,
                    expected_fps: Fraction | None = None) -> None:
    """Reject files that do not meet the basic single-range publication contract."""
    try:
        duration = float(details["format"]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 duration could not be measured.") from exc
    expected = expected_duration_ms / 1000
    if not math.isfinite(duration) or abs(duration - expected) > 0.250:
        raise ScoutError("OUTPUT_VALIDATION_FAILED",
                         f"The MP4 is incomplete: expected {expected:.3f}s, got {duration:.3f}s.")
    streams = details.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if len(video) != 1 or video[0].get("codec_name") != "h264" or video[0].get("pix_fmt") != "yuv420p":
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 must contain H.264 yuv420p video.")
    if video[0].get("sample_aspect_ratio") != "1:1" or any(
        not isinstance(video[0].get(axis), int) or video[0][axis] % 2 for axis in ("width", "height")
    ):
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 video dimensions or aspect ratio are invalid.")
    starts = []
    for stream in video + audio:
        try:
            start = float(stream["start_time"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 stream start is unknown.") from exc
        if not math.isfinite(start) or abs(start) > 0.100:
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 stream starts outside the selected range.")
        starts.append(start)
    if starts and max(starts) - min(starts) > 0.100:
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 audio and video starts are misaligned.")
    if expected_fps is not None:
        try:
            actual_fps = Fraction(video[0]["avg_frame_rate"])
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame rate is invalid.") from exc
        if actual_fps != expected_fps:
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame rate differs from the plan.")
    if source_has_audio:
        if (len(audio) != 1 or audio[0].get("codec_name") != "aac"
                or audio[0].get("profile") != "LC"
                or audio[0].get("sample_rate") != "48000"
                or audio[0].get("channels") != 2):
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 must contain 48 kHz stereo AAC audio.")
    elif audio:
        raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 unexpectedly contains audio.")


def verify_decode(path: Path, duration_ms: int, cancel=None) -> None:
    """Check short decoded samples across the file without decoding a long export twice."""
    ffmpeg, _ = require_tools()
    duration = duration_ms / 1000
    for position in sorted({0.0, max(0.0, duration / 2 - 0.25), max(0.0, duration - 0.5)}):
        if cancel is not None and cancel.is_set():
            raise ScoutError("CANCELLED", "MP4 validation was cancelled.")
        run([ffmpeg, "-hide_banner", "-loglevel", "error", "-xerror",
             "-protocol_whitelist", "file,pipe",
             "-ss", f"{position:.3f}", "-i", str(path), "-t", "0.5",
             "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", os.devnull],
            30, "OUTPUT_VALIDATION_FAILED", cancel=cancel)


def verify_cfr_packets(path: Path, duration_ms: int, fps: Fraction, cancel=None) -> None:
    """Scan video packet decode timestamps with bounded memory and time."""
    _, ffprobe = require_tools()
    args = [ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
            "-select_streams", "v:0", "-show_entries", "packet=dts_time",
            "-of", "csv=p=0", str(path)]
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    outcome: queue.Queue[int | ScoutError] = queue.Queue(maxsize=1)

    def scan() -> None:
        previous = None
        count = 0
        period = float(1 / fps)
        try:
            for raw in iter(lambda: process.stdout.readline(64), b""):
                if len(raw) >= 64 or not raw.endswith(b"\n"):
                    raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame timestamps are invalid.")
                try:
                    stamp = float(raw.strip())
                except ValueError as exc:
                    raise ScoutError("OUTPUT_VALIDATION_FAILED",
                                     "The MP4 frame timestamp is missing.") from exc
                if not math.isfinite(stamp):
                    raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame timestamp is invalid.")
                if previous is not None and abs((stamp - previous) - period) > max(0.002, period * 0.1):
                    raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame rate is not constant.")
                previous = stamp
                count += 1
            outcome.put_nowait(count)
        except ScoutError as exc:
            outcome.put_nowait(exc)
        except Exception:  # noqa: BLE001 - bounded validation thread returns a safe error
            outcome.put_nowait(ScoutError("OUTPUT_VALIDATION_FAILED",
                                          "The MP4 frame timestamps could not be read."))

    reader = threading.Thread(target=scan, daemon=True)
    reader.start()
    try:
        deadline = max(60, min(600, duration_ms // 20_000))
        until = time.monotonic() + deadline
        while True:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "MP4 validation was cancelled.")
            try:
                result = outcome.get(timeout=min(0.25, max(0, until - time.monotonic())))
                break
            except queue.Empty:
                if time.monotonic() >= until:
                    raise ScoutError("OUTPUT_VALIDATION_FAILED",
                                     "The MP4 frame timestamp scan timed out.") from None
        if isinstance(result, ScoutError):
            raise result
        if cancel is not None and cancel.is_set():
            raise ScoutError("CANCELLED", "MP4 validation was cancelled.")
        if process.wait(timeout=30):
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame timestamps could not be read.")
        expected = duration_ms * float(fps) / 1000
        if abs(result - expected) > 2:
            raise ScoutError("OUTPUT_VALIDATION_FAILED", "The MP4 frame count differs from the plan.")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        reader.join(timeout=5)



def publish_validated(staging: Path, final: Path, manifest: dict) -> None:
    """Publish media then its prepared sidecar without replacing an existing output."""
    staged_sidecar = staging.with_suffix(".json")
    sidecar = final.with_suffix(".json")
    if final.exists() or sidecar.exists():
        raise ScoutError("WRITE_FAILED", "An output filename already exists.", 409)
    media_published = False
    sidecar_prepared = False
    try:
        with staged_sidecar.open("x", encoding="utf-8") as file:
            sidecar_prepared = True
            json.dump({**manifest, "final_filename": final.name}, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        staging.rename(final)
        media_published = True
        staged_sidecar.rename(sidecar)
    except (OSError, TypeError, ValueError) as exc:
        if sidecar_prepared and not media_published:
            staged_sidecar.unlink(missing_ok=True)
        raise ScoutError("WRITE_FAILED", "The validated MP4 could not be published.", 503) from exc


def make_output_stage(output_root: Path, attempt_id: str | None = None) -> Path:
    """Create one owned, same-volume MP4 staging path for an export attempt."""
    stage_dir = output_root / (".streamscout-stage-" + uuid.uuid4().hex)
    stage_dir.mkdir(exist_ok=False)
    marker = stage_dir / ".streamscout-owned"
    try:
        owner = {"schema_version": 1, "stage_id": stage_dir.name,
                 "attempt_id": attempt_id or str(uuid.uuid4()),
                 "created_at": time.time()}
        with marker.open("x", encoding="utf-8") as file:
            json.dump(owner, file)
            file.flush()
            os.fsync(file.fileno())
    except OSError as exc:
        try:
            marker.unlink(missing_ok=True)
            stage_dir.rmdir()
        except OSError:
            pass
        raise ScoutError("WRITE_FAILED", "The export staging area could not be prepared.", 503) from exc
    return stage_dir / "output.mp4"


def owned_stage_dir(stage_dir: Path, output_root: Path) -> bool:
    """Check a direct child stage before recovering or removing known files."""
    marker = stage_dir / ".streamscout-owned"
    try:
        if (stage_dir.parent != output_root or
                not re.fullmatch(r"\.streamscout-stage-[0-9a-f]{32}", stage_dir.name) or
                not stage_dir.is_dir() or stage_dir.is_symlink() or
                stage_dir.is_junction() or not marker.is_file() or
                marker.is_symlink() or marker.is_junction() or marker.stat().st_size > 4096):
            return False
        contents = marker.read_text(encoding="utf-8")
        if contents == stage_dir.name:  # Existing stages used this marker format.
            return True
        owner = json.loads(contents)
        if not isinstance(owner, dict):
            return False
        created_at = owner.get("created_at")
        return (owner.get("schema_version") == 1 and
                owner.get("stage_id") == stage_dir.name and
                isinstance(owner.get("attempt_id"), str) and
                str(uuid.UUID(owner["attempt_id"])) == owner["attempt_id"] and
                isinstance(created_at, (int, float)) and
                not isinstance(created_at, bool) and math.isfinite(created_at))
    except (OSError, UnicodeError, ValueError, TypeError, KeyError):
        return False


def reconcile_sidecars(output_root: Path) -> int:
    """Finish sidecar publication after a crash between the two renames."""
    if not output_root.is_dir():
        return 0
    recovered = 0
    candidates = list(output_root.glob(".streamscout-*.json"))
    candidates.extend(output_root.glob(".streamscout-stage-*/output.json"))
    for staged in candidates:
        try:
            stage_dir = staged.parent if staged.parent != output_root else None
            if stage_dir is not None and not owned_stage_dir(stage_dir, output_root):
                continue
            if staged.is_symlink() or staged.is_junction() or staged.stat().st_size > 1_000_000:
                continue
            manifest = json.loads(staged.read_text(encoding="utf-8"))
            filename = manifest.get("final_filename")
            if not isinstance(filename, str) or not re.fullmatch(
                r"section-\d+-\d+-[0-9a-f]{32}\.mp4", filename
            ):
                continue
            final = output_root / filename
            sidecar = final.with_suffix(".json")
            if final.is_file() and not final.is_symlink() and not final.is_junction() \
                    and not sidecar.exists():
                staged.rename(sidecar)
                recovered += 1
                if stage_dir is not None:
                    (stage_dir / ".streamscout-owned").unlink()
                    stage_dir.rmdir()
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return recovered


def prune_abandoned_stages(output_root: Path, max_age_seconds: int = 7 * 86_400) -> int:
    """Remove old owned attempts, including unpublished prepared sidecars."""
    if not output_root.is_dir():
        return 0
    removed = 0
    for stage_dir in output_root.glob(".streamscout-stage-*"):
        if not owned_stage_dir(stage_dir, output_root):
            continue
        try:
            children = list(stage_dir.iterdir())
            if any(item.name not in {".streamscout-owned", "output.mp4", "output.json"}
                   or item.is_symlink() or item.is_junction() for item in children):
                continue
            staged_sidecar = stage_dir / "output.json"
            if staged_sidecar.exists():
                if staged_sidecar.stat().st_size > 1_000_000:
                    continue
                manifest = json.loads(staged_sidecar.read_text(encoding="utf-8"))
                filename = manifest.get("final_filename")
                if not isinstance(filename, str) or not re.fullmatch(
                    r"section-\d+-\d+-[0-9a-f]{32}\.mp4", filename
                ) or (output_root / filename).exists():
                    continue
            newest = max(item.stat().st_mtime for item in children)
            if time.time() - newest < max_age_seconds:
                continue
            (stage_dir / "output.mp4").unlink(missing_ok=True)
            staged_sidecar.unlink(missing_ok=True)
            (stage_dir / ".streamscout-owned").unlink()
            stage_dir.rmdir()
            removed += 1
        except (OSError, ValueError, TypeError, UnicodeError, AttributeError):
            continue
    return removed


def get_section(url: str, start_ms: int, end_ms: int, target: Path, format_selector: str,
                progress=None, hls_only: bool = False,
                source_duration_ms: int | None = None,
                max_bytes: int | None = None, cancel=None) -> AcquiredSection:
    require_tools()
    if not 0 <= start_ms < end_ms or end_ms - start_ms < 1000:
        raise ScoutError("INVALID_RANGE", "Invalid source interval.")
    target.parent.mkdir(parents=True, exist_ok=True)
    retrieval_end_ms = end_ms
    if source_duration_ms is not None and source_duration_ms > end_ms:
        retrieval_end_ms = min(source_duration_ms, end_ms + ACQUISITION_TAIL_CONTEXT_MS)
    section = f"*{start_ms / 1000:.3f}-{retrieval_end_ms / 1000:.3f}"
    args = [sys.executable, "-m", "yt_dlp", *controlled_ytdlp_args(),
            "--no-playlist", "--no-overwrites",
            "--abort-on-unavailable-fragments", "--fragment-retries", "2", "--socket-timeout", "30",
            "--downloader-args", FFMPEG_HTTP_RECONNECT +
            (" -seg_max_retry 2" if hls_only else ""),
            "--download-sections", section, "-f", format_selector, "--merge-output-format", "mp4",
            "-o", str(target), url]
    deadline = time.monotonic() + max(300, int((end_ms - start_ms) / 1000) * 4)
    observation = None
    for attempt in range(2):
        try:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "Media retrieval was cancelled.")
            remaining = math.ceil(deadline - time.monotonic())
            if remaining <= 0:
                raise ScoutError("NETWORK_TIMEOUT", "Media retrieval exceeded its time limit.", 504)
            with guarded_proxy((max_bytes or 4 * 1024**3) + 64 * 1024**2) as proxy:
                protected = args[:-1] + ["--proxy", proxy.url, args[-1]]
                observation = run_with_output_watch(protected, remaining,
                                                    target, "RANGE_UNSUPPORTED", progress=progress,
                                                    max_bytes=max_bytes,
                                                    **({"cancel": cancel} if cancel is not None else {}))
            file_bytes = matching_file_bytes(target)
            if proxy.received_bytes == 0 or (file_bytes > 100_000 and
                                             proxy.received_bytes < file_bytes // 2):
                raise ScoutError("RANGE_UNSUPPORTED",
                                 "The media transport did not use its guarded connection.")
            break
        except ScoutError as exc:
            observed_bytes = matching_file_bytes(target)
            for file in target.parent.glob(target.stem + "*"):
                if file.is_file():
                    file.unlink()
            transient = exc.code in {"NETWORK_TIMEOUT", "SOURCE_SERVER_ERROR"}
            if attempt == 0 and transient and observed_bytes == 0:
                if cancel is not None:
                    cancel.wait(2)
                else:
                    time.sleep(2)
                continue
            if observed_bytes > 0:
                raise ScoutError(exc.code, exc.message +
                                 " The partial temporary file cannot be resumed and was removed.",
                                 exc.status) from exc
            raise
    files = [p for p in target.parent.glob(target.stem + "*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".ts", ".m4a"}]
    if len(files) != 1:
        for file in target.parent.glob(target.stem + "*"):
            if file.is_file():
                file.unlink()
        raise ScoutError("RANGE_UNSUPPORTED", "The selected interval was not retrieved as one file.")
    return AcquiredSection(files[0], start_ms, end_ms,
                           retrieval_end_ms=retrieval_end_ms,
                           file_observation=observation)


def export_one(url: str, start_ms: int, end_ms: int, height: int | None, work: Path,
               output_root: Path, progress=None, hls_only: bool = False,
               source_duration_ms: int | None = None, encode_profile: str = "faster",
               estimate_height: int | None = None, cancel=None,
               attempt_id: str | None = None, source_has_audio: bool = True) -> dict:
    started_at = time.monotonic()
    ffmpeg, _ = require_tools()
    if height is not None and (height < 144 or height > 4320):
        raise ScoutError("FORMAT_UNAVAILABLE", "Choose an available output resolution.")
    if encode_profile not in ENCODER_PROFILES:
        raise ScoutError("INVALID_ENCODER_PROFILE", "Choose a supported encoding speed.")
    preset, crf = ENCODER_PROFILES[encode_profile]
    selector = (f"bv*[height={height}]+ba/b[height={height}]" if height else "bv*+ba/b")
    if not source_has_audio:
        selector = f"bv[height={height}]" if height else "bv"
    work.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)
    capacity = export_capacity(work, output_root, end_ms - start_ms,
                               estimate_height or height or 4320)
    if not capacity["enough_space"]:
        raise ScoutError("INSUFFICIENT_STORAGE",
                         "Free space is below the estimated export peak plus the 2 GiB reserve.", 507)
    expected_copy = capacity["estimated_copy_bytes"]
    scratch = work / ("source-" + uuid.uuid4().hex + ".mp4")
    acquisition_started_at = time.monotonic()
    acquisition = get_section(url, start_ms, end_ms, scratch, selector, progress,
                              hls_only, source_duration_ms, expected_copy,
                              **({"cancel": cancel} if cancel is not None else {}))
    retrieval_ms = round((time.monotonic() - acquisition_started_at) * 1000)
    acquired = acquisition.path
    staging = None
    try:
        if acquisition.source_start_ms != start_ms or acquisition.source_end_ms != end_ms:
            raise ScoutError("RANGE_UNSUPPORTED", "The retrieved range does not match the export plan.")
        # Acquisition has already consumed scratch space. Recheck the allowance
        # for the output copy before committing CPU time to encoding.
        ensure_disk_reserve(output_root, expected_copy)
        staging = make_output_stage(output_root, attempt_id)
        final = output_root / (f"section-{start_ms}-{end_ms}-{uuid.uuid4().hex}.mp4")
        source_probe_started_at = time.monotonic()
        acquired_details = probe(acquired, **({"cancel": cancel} if cancel is not None else {}))
        source_probe_ms = round((time.monotonic() - source_probe_started_at) * 1000)
        validate_acquired_span(acquired_details, end_ms - start_ms)
        source_video = next((s for s in acquired_details.get("streams", [])
                             if s.get("codec_type") == "video"), None)
        if source_video.get("sample_aspect_ratio") not in {None, "1:1", "0:1"}:
            raise ScoutError("FORMAT_UNAVAILABLE", "Non-square source pixels are not supported yet.")
        fps = source_frame_rate(source_video)
        try:
            used_fallback_fps = Fraction(str(source_video.get("r_frame_rate"))) != fps
        except (ValueError, ZeroDivisionError):
            used_fallback_fps = True
        fps_text = f"{fps.numerator}/{fps.denominator}"
        duration_text = f"{(end_ms - start_ms) / 1000:.3f}"
        source_has_audio = any(s.get("codec_type") == "audio" for s in acquired_details.get("streams", []))
        acquisition_ms = round((time.monotonic() - acquisition_started_at) * 1000)
        if progress:
            progress({"stage": "encoding", "encoded_ms": 0,
                      "duration_ms": end_ms - start_ms, "percent": 0, "speed": None})
        # FFmpeg section copy can retain earlier keyframe packets. Trim decoded timestamps
        # explicitly and reset both streams to a common zero origin before normalization.
        encoding_started_at = time.monotonic()
        encode_args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                       "-progress", "pipe:1", "-nostats",
                       "-protocol_whitelist", "file,pipe", "-i", str(acquired),
                       "-map", "0:v:0"]
        if source_has_audio:
            encode_args += ["-map", "0:a:0"]
        video_filter = (f"trim=start=0:end={duration_text},setpts=PTS-STARTPTS,"
                        f"fps=fps={fps_text}:round=near,"
                        "pad=ceil(iw/2)*2:ceil(ih/2)*2,setsar=1")
        encode_args += ["-t", duration_text, "-c:v", "libx264", "-preset", preset,
                        "-crf", crf, "-vf", video_filter,
                        "-pix_fmt", "yuv420p"]
        if source_has_audio:
            encode_args += ["-af", f"atrim=start=0:end={duration_text},asetpts=PTS-STARTPTS",
                            "-c:a", "aac", "-b:a", "192k", "-profile:a", "aac_low",
                            "-ar", "48000", "-ac", "2"]
        encode_args += ["-movflags", "+faststart", str(staging)]
        run_ffmpeg_with_progress(encode_args, end_ms - start_ms,
             max(3600, (end_ms - start_ms) // 1000 * 4), "ENCODE_FAILED",
             progress, output_root, staging, expected_copy,
             **({"cancel": cancel} if cancel is not None else {}))
        encoding_ms = round((time.monotonic() - encoding_started_at) * 1000)
        validation_started_at = time.monotonic()
        if cancel is not None and cancel.is_set():
            raise ScoutError("CANCELLED", "MP4 export was cancelled.")
        if progress:
            progress({"stage": "validating", "percent": 99})
        details = probe(staging, **({"cancel": cancel} if cancel is not None else {}))
        validate_output(details, end_ms - start_ms, source_has_audio, fps)
        verify_cfr_packets(staging, end_ms - start_ms, fps,
                           **({"cancel": cancel} if cancel is not None else {}))
        verify_decode(staging, end_ms - start_ms,
                      **({"cancel": cancel} if cancel is not None else {}))
        validation_ms = round((time.monotonic() - validation_started_at) * 1000)
        publication_started_at = time.monotonic()
        if cancel is not None and cancel.is_set():
            raise ScoutError("CANCELLED", "MP4 export was cancelled.")
        manifest = {"schema_version": 1, "source_url": url,
                    "source_start_ms": start_ms, "source_end_ms": end_ms,
                    "requested_height": height, "encode_profile": encode_profile,
                    "encoder_preset": preset, "encoder_crf": int(crf),
                    "frame_rate": fps_text,
                    "frame_rate_origin": "fallback_30" if used_fallback_fps
                    else "source_nominal",
                    "timestamp_mapping": {
                        "source_origin_ms": acquisition.source_start_ms,
                        "local_origin_ms": acquisition.local_origin_ms,
                        "retrieval_end_ms": acquisition.retrieval_end_ms
                        or acquisition.source_end_ms,
                        "basis": acquisition.mapping_basis,
                        "source_continuity_verified": False,
                    },
                    "format": {key: value for key, value in details.get("format", {}).items()
                               if key in {"format_name", "duration", "size", "bit_rate"}}}
        publish_validated(staging, final, manifest)
        if progress:
            progress({"stage": "complete", "percent": 100})
        output_bytes = final.stat().st_size
        return {"path": str(final), "filename": final.name, "bytes": output_bytes,
                "timings_ms": {
                    "acquisition": acquisition_ms,
                    "range_retrieval": retrieval_ms,
                    "source_probe": source_probe_ms,
                    "encoding": encoding_ms,
                    "validation": validation_ms,
                    "publication": round((time.monotonic() - publication_started_at) * 1000),
                    "total": round((time.monotonic() - started_at) * 1000),
                },
                "file_observation": (vars(acquisition.file_observation).copy()
                                     if acquisition.file_observation else None)}
    finally:
        if staging is not None and staging.exists():
            staging.unlink()
        if acquired.exists():
            acquired.unlink()
        if staging is not None:
            stage_dir = staging.parent
            if owned_stage_dir(stage_dir, output_root) and not staging.with_suffix(".json").exists():
                (stage_dir / ".streamscout-owned").unlink()
                stage_dir.rmdir()
