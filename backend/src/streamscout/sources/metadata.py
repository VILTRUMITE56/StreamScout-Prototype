"""Bounded yt-dlp metadata adapter."""

import json
import os
import subprocess
import sys
import threading
import time

from streamscout.errors import ScoutError
from streamscout.media import controlled_ytdlp_args, find_media_tools
from streamscout.sources.safe_proxy import guarded_child_env, guarded_proxy
from streamscout.sources.urls import SourceRef

METADATA_LIMIT = 4_000_000
ERROR_LIMIT = 65_536


def _stop_extractor(process: subprocess.Popen) -> None:
    """Stop the extractor and its children before releasing its output pipes."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=5)


def run_bounded_metadata(args: list[str], timeout: int = 60,
                         output_limit: int = METADATA_LIMIT, cancel=None) -> tuple[int, bytes, bytes]:
    """Retain bounded stdout/stderr while draining both extractor pipes."""
    try:
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=guarded_child_env(args))
    except OSError as exc:
        raise ScoutError("SOURCE_UNAVAILABLE", "The source extractor could not start.", 503) from exc
    outputs: list[list[bytes]] = [[], []]
    limits = (output_limit, ERROR_LIMIT)
    exceeded = threading.Event()

    def drain(stream, index: int) -> None:
        retained = 0
        while chunk := stream.read(65_536):
            remaining = limits[index] - retained
            if len(chunk) > remaining:
                exceeded.set()
            if remaining > 0:
                outputs[index].append(chunk[:remaining])
                retained += min(remaining, len(chunk))

    threads = [threading.Thread(target=drain, args=(stream, index), daemon=True)
               for index, stream in enumerate((process.stdout, process.stderr))]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    try:
        while process.poll() is None:
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "Source inspection was cancelled.")
            if exceeded.is_set():
                raise ScoutError("SOURCE_UNAVAILABLE", "The source returned excessive metadata.")
            if time.monotonic() >= deadline:
                raise ScoutError("NETWORK_TIMEOUT", "Source inspection timed out.", 504)
            time.sleep(0.05)
        for thread in threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in threads):
            raise ScoutError("SOURCE_UNAVAILABLE", "The source extractor did not finish reading.")
        if exceeded.is_set():
            raise ScoutError("SOURCE_UNAVAILABLE", "The source returned excessive metadata.")
        return process.returncode, b"".join(outputs[0]), b"".join(outputs[1])
    finally:
        _stop_extractor(process)
        for stream in (process.stdout, process.stderr):
            stream.close()


def inspect_source(source: SourceRef, cancel=None) -> dict:
    find_media_tools()
    with guarded_proxy(64 * 1024**2) as proxy:
        args = [sys.executable, "-m", "yt_dlp", *controlled_ytdlp_args(),
                "--no-playlist", "--dump-single-json", "--skip-download",
                "--proxy", proxy.url, source.canonical_url]
        returncode, stdout, stderr = run_bounded_metadata(
            args, **({"cancel": cancel} if cancel is not None else {}))
    if returncode == 0 and proxy.received_bytes == 0:
        raise ScoutError("SOURCE_UNAVAILABLE", "Source inspection did not use its guarded connection.")
    if returncode:
        if b"NO_CERTIFICATE_OR_CRL_FOUND" in stderr or b"CERTIFICATE_VERIFY_FAILED" in stderr:
            raise ScoutError("LOCAL_CERTIFICATE_ERROR",
                             "Local HTTPS certificates are unavailable or damaged. Run StreamScout doctor.", 503)
        raise ScoutError("SOURCE_UNAVAILABLE", "The source could not be inspected.", 422)
    try:
        data = json.loads(stdout)
        duration = data.get("duration")
        if data.get("is_live") or data.get("live_status") in {"is_live", "is_upcoming"}:
            raise ScoutError("LIVE_UNSUPPORTED", "Wait for the recording to finish.")
        if not isinstance(duration, (int, float)) or not 0 < duration <= 86_400:
            raise ScoutError("DURATION_REQUIRED", "A finite recording duration up to 24 hours is required.")
        formats = data.get("formats") or []
        video = [f for f in formats if f.get("vcodec") not in {None, "none"}]
        playable = [f for f in formats if f.get("vcodec") not in {None, "none"}
                    or f.get("acodec") not in {None, "none"}]
        if not video:
            raise ScoutError("FORMAT_UNAVAILABLE", "No usable video format was found.")
        extracted_id = str(data.get("id"))
        if source.platform == "twitch" and extracted_id.startswith("v"):
            extracted_id = extracted_id[1:]
        if extracted_id != source.video_id:
            raise ScoutError("MEDIA_CHANGED", "The inspected source did not match the requested video.")
        return {
            "platform": source.platform,
            "video_id": source.video_id,
            "canonical_url": source.canonical_url,
            "title": data.get("title") or source.video_id,
            "thumbnail_url": data.get("thumbnail"),
            "duration_ms": round(duration * 1000),
            "has_audio": any(f.get("acodec") not in {None, "none"} for f in formats),
            "audio_only": any(f.get("vcodec") == "none" and f.get("acodec") not in {None, "none"} for f in formats),
            "heights": sorted({int(f["height"]) for f in video if isinstance(f.get("height"), int)}),
            "hls_only": all(f.get("protocol") in {"m3u8", "m3u8_native"} for f in playable),
        }
    except (ValueError, TypeError, KeyError) as exc:
        raise ScoutError("SOURCE_UNAVAILABLE", "The source returned invalid metadata.") from exc
