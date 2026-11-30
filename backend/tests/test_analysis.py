import io
import threading
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest

from streamscout.analysis import (
    CORE_SAMPLES,
    SupervisedPcm,
    analyze,
    group_activity,
    pcm_cores,
    score_bins,
)
from streamscout.errors import ScoutError


def test_silence_and_activity():
    silence = np.zeros(16000 * 3, dtype=np.float32)
    assert score_bins(silence) == [0, 0, 0]
    wave = np.sin(np.arange(16000 * 3) / 16000 * 2 * np.pi * 440).astype(np.float32) * 0.5
    scores = score_bins(np.concatenate([silence, wave]))
    assert scores[:3] == [0, 0, 0]
    assert max(scores[3:]) >= 50
    candidates = group_activity(scores, 6000)
    assert len(candidates) == 1
    assert candidates[0]["end_ms"] <= 6000


def test_long_group_splits_at_quiet_bins_and_scores_each_section():
    scores = [90] * 1500 + [0] + [70] * 1399 + [0] + [55] * 1100
    candidates = group_activity(scores, len(scores) * 1000)
    assert [(item["start_ms"], item["end_ms"]) for item in candidates] == [
        (0, 1_500_000), (1_500_000, 2_900_000), (2_900_000, 4_001_000),
    ]
    assert [item["activity_score"] for item in candidates] == [90, 70, 55]


def test_short_final_frame_and_bounded_history():
    assert score_bins(np.ones(159, dtype=np.float32)) == []
    for length in (160, 200, 319, 320):
        assert len(score_bins(np.ones(length, dtype=np.float32))) == 1

    samples = np.linspace(-0.8, 0.8, 16000 * 65, dtype=np.float32)
    expected = score_bins(samples)
    history: list[float] = []
    actual = score_bins(samples[:16000 * 40], history)
    actual.extend(score_bins(samples[16000 * 40:], history))
    assert actual == expected
    assert len(history) == 30


def test_pcm_chunk_boundaries_match_whole_source_with_short_pipe_reads():
    class ShortRead(io.BytesIO):
        def read(self, count=-1):
            return super().read(min(count, 1021))

    sample_count = CORE_SAMPLES + 16_160
    samples = np.full(sample_count, 0.01, dtype="<f4")
    samples[CORE_SAMPLES - 160:CORE_SAMPLES + 160] = 0.9
    expected = score_bins(samples)
    history: list[float] = []
    actual = []
    owned_total = 0
    for chunk, owned in pcm_cores(ShortRead(samples.tobytes())):
        actual.extend(score_bins(chunk, history, owned))
        owned_total += owned
    assert owned_total == sample_count
    assert actual == expected
    assert len(history) == 30


def test_analysis_reports_partial_pcm_coverage_in_milliseconds(tmp_path, monkeypatch):
    monkeypatch.setattr("streamscout.analysis.require_tools", lambda: ("ffmpeg", "ffprobe"))
    monkeypatch.setattr("streamscout.analysis.guarded_proxy",
                        lambda _limit: nullcontext(SimpleNamespace(
                            url="http://127.0.0.1:9999", received_bytes=100)))

    def fake_download(args, *_args, **_kwargs):
        output = args[args.index("-o") + 1]
        from pathlib import Path
        Path(output.replace("%(ext)s", "mp4")).write_bytes(b"fixture")

    monkeypatch.setattr("streamscout.analysis.run_with_output_watch", fake_download)

    class Decoder:
        stdout = io.BytesIO(np.full(160, 0.1, dtype="<f4").tobytes())

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr("streamscout.analysis.subprocess.Popen", lambda *_args, **_kwargs: Decoder())
    updates = []
    result = analyze("https://example.invalid/fixture", 10_000, tmp_path,
                     progress=updates.append)
    assert result["analyzed_ms"] == 10
    assert all(candidate["end_ms"] <= 10 for candidate in result["candidates"])
    assert [update["stage"] for update in updates] == ["downloading", "decoding", "decoding"]
    assert updates[-1]["analyzed_ms"] == 10
    assert not list(tmp_path.glob("analysis-audio-*"))


def test_analysis_removes_partial_owned_download_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("streamscout.analysis.require_tools", lambda: ("ffmpeg", "ffprobe"))

    def fail_download(args, *_args, **_kwargs):
        output = args[args.index("-o") + 1]
        from pathlib import Path
        Path(output.replace("%(ext)s", "mp4.part")).write_bytes(b"partial")
        raise ScoutError("NETWORK_TIMEOUT", "The selected media stopped downloading.")

    monkeypatch.setattr("streamscout.analysis.run_with_output_watch", fail_download)
    with pytest.raises(ScoutError) as error:
        analyze("https://example.invalid/fixture", 10_000, tmp_path)
    assert error.value.code == "NETWORK_TIMEOUT"
    assert not list(tmp_path.glob("analysis-audio-*"))


def test_analysis_counts_existing_session_scratch_before_download(tmp_path, monkeypatch):
    (tmp_path / "leftover.part").write_bytes(b"leftover media")
    monkeypatch.setattr("streamscout.analysis.require_tools", lambda: ("ffmpeg", "ffprobe"))
    monkeypatch.setattr("streamscout.analysis.ANALYSIS_AUDIO_LIMIT_BYTES", 10)
    with pytest.raises(ScoutError) as error:
        analyze("https://example.invalid/fixture", 10_000, tmp_path)
    assert error.value.code == "SCRATCH_LIMIT"
    assert (tmp_path / "leftover.part").read_bytes() == b"leftover media"

def test_pcm_read_can_cancel_while_decoder_is_blocked():
    cancel = threading.Event()
    reader_started = threading.Event()
    release_reader = threading.Event()

    class StalledDecoder:
        def read(self, _size):
            reader_started.set()
            release_reader.wait()
            return b""

    pcm = SupervisedPcm(StalledDecoder(), cancel)
    try:
        assert reader_started.wait(2)
        cancel.set()
        with pytest.raises(ScoutError) as error:
            pcm.read(65536)
        assert error.value.code == "CANCELLED"
    finally:
        pcm.stop.set()
        release_reader.set()
        pcm.thread.join(timeout=2)
