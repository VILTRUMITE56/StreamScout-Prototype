"""CPU-only audio feature extraction and candidate grouping."""

import math
import queue
import statistics
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import BinaryIO

import numpy as np

from streamscout.errors import ScoutError
from streamscout.media import (
    controlled_ytdlp_args,
    ensure_disk_reserve,
    require_tools,
    run_with_output_watch,
)
from streamscout.sources.safe_proxy import guarded_proxy

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 320
HOP_SAMPLES = 160
CORE_SAMPLES = SAMPLE_RATE * 120
ANALYSIS_AUDIO_LIMIT_BYTES = 1_500_000_000


def scratch_usage(work: Path) -> int:
    """Count existing session scratch so a new analysis cannot ignore old partial files."""
    total = 0
    for path in work.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ScoutError("CLEANUP_PENDING", "Temporary storage contains a link.", 409)
        if path.is_file():
            total += path.stat().st_size
    return total


def score_bins(samples: np.ndarray, history: list[float] | None = None,
               owned_samples: int | None = None) -> list[int]:
    """Return one-second scores using the SRS baseline."""
    owned = len(samples) if owned_samples is None else owned_samples
    if not 0 <= owned <= len(samples):
        raise ValueError("Owned samples must be within the supplied PCM buffer.")
    bins: list[int] = []
    levels: list[float] = history if history is not None else []
    for second in range(math.ceil(owned / SAMPLE_RATE)):
        start = second * SAMPLE_RATE
        stop = min(start + SAMPLE_RATE, owned)
        if stop - start < HOP_SAMPLES:
            break
        rms_frames: list[float] = []
        peaks: list[float] = []
        for offset in range(start, stop, HOP_SAMPLES):
            frame = samples[offset:offset + FRAME_SAMPLES]
            if len(frame) < HOP_SAMPLES:
                break
            rms_frames.append(20 * math.log10(max(float(np.sqrt(np.mean(frame * frame))), 1e-9)))
            peaks.append(20 * math.log10(max(float(np.max(np.abs(frame))), 1e-9)))
        level = statistics.median(rms_frames)
        peak = max(peaks)
        prior = levels[-30:]
        if len(prior) < 5:
            baseline, scale = -45.0, 6.0
        else:
            baseline = statistics.median(prior)
            mad = statistics.median(abs(x - baseline) for x in prior)
            scale = max(1.4826 * mad, 3.0)
        clamp = lambda value: min(1.0, max(0.0, value))
        relative = clamp((level - baseline) / (4 * scale))
        transient = clamp((peak - baseline - 6) / 24)
        absolute = clamp((level + 45) / 30)
        score = math.floor(100 * (0.60 * relative + 0.25 * transient + 0.15 * absolute) + 0.5)
        bins.append(0 if level < -60 else score)
        levels.append(level)
        if len(levels) > 30:
            del levels[:-30]
    return bins


def _read_up_to(stream: BinaryIO, count: int) -> bytes:
    parts: list[bytes] = []
    remaining = count
    while remaining:
        part = stream.read(remaining)
        if not part:
            break
        parts.append(part)
        remaining -= len(part)
    return b"".join(parts)


class SupervisedPcm:
    """Bound reads while allowing the worker to notice cancellation and stalls."""

    def __init__(self, stream: BinaryIO, cancel):
        self.cancel = cancel
        self.pending = b""
        self.eof = False
        self.stop = threading.Event()
        self.chunks: queue.Queue[bytes | OSError] = queue.Queue(maxsize=2)
        self.thread = threading.Thread(target=self._read, args=(stream,), daemon=True)
        self.thread.start()

    def _read(self, stream: BinaryIO) -> None:
        while not self.stop.is_set():
            try:
                chunk = getattr(stream, "read1", stream.read)(65536)
            except OSError as exc:
                chunk = exc
            while not self.stop.is_set():
                try:
                    self.chunks.put(chunk, timeout=0.25)
                    break
                except queue.Full:
                    continue
            if not chunk or isinstance(chunk, OSError):
                return

    def read(self, count: int) -> bytes:
        if self.pending:
            chunk, self.pending = self.pending[:count], self.pending[count:]
            return chunk
        if self.eof:
            return b""
        deadline = time.monotonic() + 30
        while True:
            if self.cancel is not None and self.cancel.is_set():
                raise ScoutError("CANCELLED", "Audio analysis was cancelled.")
            try:
                chunk = self.chunks.get(timeout=0.25)
            except queue.Empty:
                if time.monotonic() >= deadline:
                    raise ScoutError("DECODE_TIMEOUT", "Audio decoding stopped producing output.", 504) from None
                continue
            if isinstance(chunk, OSError):
                raise ScoutError("DECODE_FAILED", "Audio output could not be read.") from chunk
            self.eof = not chunk
            self.pending = chunk[count:]
            return chunk[:count]


def pcm_cores(stream: BinaryIO) -> Iterator[tuple[np.ndarray, int]]:
    """Yield bounded core PCM with one frame-hop lookahead and no duplicated ownership."""
    core_bytes = CORE_SAMPLES * 4
    lookahead_bytes = HOP_SAMPLES * 4
    carry = b""
    while True:
        data = carry + _read_up_to(stream, core_bytes + lookahead_bytes - len(carry))
        data = data[:len(data) // 4 * 4]
        if not data:
            return
        if len(data) >= core_bytes + lookahead_bytes:
            yield np.frombuffer(data, dtype="<f4"), CORE_SAMPLES
            carry = data[core_bytes:]
        else:
            yield np.frombuffer(data, dtype="<f4"), len(data) // 4
            return


def group_activity(scores: list[int], duration_ms: int, threshold: int = 50) -> list[dict]:
    active = [i for i, value in enumerate(scores) if value >= threshold]
    if not active:
        return []
    runs: list[list[int]] = []
    for second in active:
        if runs and second - runs[-1][-1] <= 3:
            runs[-1].append(second)
        else:
            runs.append([second])
    retained = [r for r in runs if len(r) >= 2 or max(scores[i] for i in r) >= 85]
    groups: list[list[int]] = []
    for run in retained:
        if groups and run[0] - groups[-1][-1] - 1 <= 120:
            groups[-1].extend(run)
        else:
            groups.append(run[:])
    result = []
    for group in groups:
        start = max(0, (group[0] - 30) * 1000)
        end = min(duration_ms, (group[-1] + 61) * 1000)
        boundaries = [start]
        while end - boundaries[-1] > 1_800_000:
            earliest = math.ceil((boundaries[-1] + 1_200_000) / 1000)
            latest = min(len(scores) - 1, (boundaries[-1] + 1_800_000) // 1000)
            split_second = min(range(earliest, latest + 1), key=lambda i: (scores[i], i))
            boundaries.append(split_second * 1000)
        boundaries.append(end)
        for segment_start, segment_end in pairwise(boundaries):
            active_scores = sorted(scores[i] for i in group if segment_start <= i * 1000 < segment_end)
            if not active_scores:
                continue
            score = active_scores[math.ceil(0.9 * len(active_scores)) - 1]
            result.append({"id": str(uuid.uuid4()), "start_ms": segment_start,
                           "end_ms": segment_end, "activity_score": score})
    return result


def analyze(url: str, duration_ms: int, work: Path, threshold: int = 50,
            audio_only: bool = True, progress=None, cancel=None) -> dict:
    ffmpeg, _ = require_tools()
    work.mkdir(parents=True, exist_ok=True)
    ensure_disk_reserve(work)
    available_scratch = ANALYSIS_AUDIO_LIMIT_BYTES - scratch_usage(work)
    if available_scratch <= 0:
        raise ScoutError("SCRATCH_LIMIT", "Audio analysis has no temporary storage budget left.", 507)
    audio_name = "analysis-audio-" + uuid.uuid4().hex
    audio = work / (audio_name + ".%(ext)s")
    selector = "ba" if audio_only else "best[height<=480]"
    process = None
    pcm = None
    try:
        if progress:
            progress({"stage": "downloading", "downloaded_bytes": 0, "speed_bps": None})
        with guarded_proxy(available_scratch + 64 * 1024**2) as proxy:
            run_with_output_watch([sys.executable, "-m", "yt_dlp", *controlled_ytdlp_args(),
                 "--no-playlist", "--abort-on-unavailable-fragments", "--fragment-retries", "2",
                 "--concurrent-fragments", "8", "--socket-timeout", "15", "-f", selector,
                 "-o", str(audio), "--proxy", proxy.url, url],
                 max(300, duration_ms // 1000 * 3), work / audio_name,
                 "NO_AUDIO", progress=progress, max_bytes=available_scratch, cancel=cancel)
        acquired_bytes = sum(p.stat().st_size for p in work.glob(audio_name + ".*") if p.is_file())
        if proxy.received_bytes == 0 or (acquired_bytes > 100_000 and
                                         proxy.received_bytes < acquired_bytes // 2):
            raise ScoutError("NO_AUDIO", "Audio retrieval did not use its guarded connection.")
        matches = [p for p in work.glob(audio_name + ".*")
                   if p.is_file() and p.suffix not in {".part", ".ytdl"}]
        if len(matches) != 1:
            raise ScoutError("NO_AUDIO", "An audio-only source could not be acquired.")
        if matches[0].stat().st_size == 0:
            raise ScoutError("NO_AUDIO", "The source audio download was empty.")
        process = subprocess.Popen([ffmpeg, "-v", "error", "-protocol_whitelist", "file,pipe",
                                    "-i", str(matches[0]), "-ac", "1", "-ar", "16000",
                                    "-f", "f32le", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        scores: list[int] = []
        history: list[float] = []
        decoded_samples = 0
        if progress:
            progress({"stage": "decoding", "analyzed_ms": 0,
                      "duration_ms": duration_ms, "percent": 0})
        assert process.stdout is not None
        pcm = SupervisedPcm(process.stdout, cancel)
        for samples, core_samples in pcm_cores(pcm):
            if cancel is not None and cancel.is_set():
                raise ScoutError("CANCELLED", "Audio analysis was cancelled.")
            owned = min(core_samples, max(0, duration_ms * SAMPLE_RATE // 1000 - decoded_samples))
            if owned:
                scores.extend(score_bins(samples, history, owned))
                decoded_samples += owned
                if progress:
                    analyzed_ms = decoded_samples * 1000 // SAMPLE_RATE
                    progress({"stage": "decoding", "analyzed_ms": analyzed_ms,
                              "duration_ms": duration_ms,
                              "percent": min(99, analyzed_ms * 100 // max(1, duration_ms))})
        if process.wait(timeout=30):
            raise ScoutError("DECODE_FAILED", "The source audio could not be decoded.")
        analyzed_ms = decoded_samples * 1000 // SAMPLE_RATE
        return {"candidates": group_activity(scores, analyzed_ms, threshold),
                "analyzed_ms": analyzed_ms, "duration_ms": duration_ms}
    finally:
        if pcm is not None:
            pcm.stop.set()
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if pcm is not None:
            pcm.thread.join(timeout=2)
            if not pcm.thread.is_alive():
                process.stdout.close()
        for temporary in work.glob(audio_name + ".*"):
            if temporary.is_file() and not temporary.is_symlink() and not temporary.is_junction():
                temporary.unlink(missing_ok=True)
