import copy
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from streamscout.errors import ScoutError
from streamscout.media import (
    AcquiredSection,
    export_one,
    probe,
    require_tools,
    source_frame_rate,
    validate_acquired_span,
    validate_output,
    verify_cfr_packets,
)


@pytest.fixture
def valid_details():
    return {
        "format": {"duration": "10.000"},
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p",
             "sample_aspect_ratio": "1:1", "width": 1920, "height": 1080,
             "start_time": "0.000"},
            {"codec_type": "audio", "codec_name": "aac", "profile": "LC", "sample_rate": "48000",
             "channels": 2, "start_time": "0.000"},
        ],
    }


def test_validation_accepts_matching_audio_and_video_only_outputs(valid_details):
    validate_output(valid_details, 10_000, source_has_audio=True)
    video_only = copy.deepcopy(valid_details)
    video_only["streams"].pop()
    validate_output(video_only, 10_000, source_has_audio=False)


@pytest.mark.parametrize("duration", ["9.749", "10.251", "nan"])
def test_validation_rejects_short_long_or_unmeasurable_output(valid_details, duration):
    valid_details["format"]["duration"] = duration
    with pytest.raises(ScoutError, match="duration|incomplete") as error:
        validate_output(valid_details, 10_000, source_has_audio=True)
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


@pytest.mark.parametrize("field,value", [("sample_rate", "44100"), ("channels", 1)])
def test_validation_rejects_wrong_audio_contract(valid_details, field, value):
    valid_details["streams"][1][field] = value
    with pytest.raises(ScoutError) as error:
        validate_output(valid_details, 10_000, source_has_audio=True)
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


@pytest.mark.parametrize("rate,expected", [
    ("30000/1001", Fraction(30000, 1001)),
    ("0/0", Fraction(30, 1)),
    ("500/1", Fraction(30, 1)),
])
def test_source_nominal_frame_rate_or_fallback(rate, expected):
    assert source_frame_rate({"r_frame_rate": rate}) == expected


def test_validation_rejects_wrong_output_frame_rate(valid_details):
    valid_details["streams"][0]["avg_frame_rate"] = "24/1"
    with pytest.raises(ScoutError) as error:
        validate_output(valid_details, 10_000, source_has_audio=True,
                        expected_fps=Fraction(30, 1))
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


@pytest.mark.parametrize("start", ["0.101", "nan", None])
def test_validation_rejects_late_or_unknown_output_start(valid_details, start):
    valid_details["streams"][0]["start_time"] = start
    with pytest.raises(ScoutError) as error:
        validate_output(valid_details, 10_000, source_has_audio=True)
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


def test_local_probe_cannot_follow_nested_network_reference(tmp_path: Path):
    try:
        require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    manifest = tmp_path / "untrusted.m3u8"
    manifest.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n"
                        "http://127.0.0.1:9/private.ts\n#EXT-X-ENDLIST\n", encoding="ascii")
    with pytest.raises(ScoutError) as error:
        probe(manifest)
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


def test_cfr_packet_scan_rejects_missing_middle_frame(tmp_path: Path):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    output = tmp_path / "vfr.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=160x90:rate=10:duration=3",
                    "-vf", r"select=not(eq(n\,15))", "-fps_mode", "vfr",
                    "-c:v", "libx264", "-preset", "ultrafast", str(output)],
                   capture_output=True, check=True, timeout=20)
    with pytest.raises(ScoutError) as error:
        verify_cfr_packets(output, 3000, Fraction(10, 1))
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"


def test_video_only_export_normalizes_missing_pixel_aspect_ratio(tmp_path, monkeypatch):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    source = tmp_path / "source.mp4"
    subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=2",
        "-vf", "setsar=0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(source),
    ], capture_output=True, check=True, timeout=45)
    assert next(s for s in probe(source)["streams"] if s["codec_type"] == "video").get(
        "sample_aspect_ratio") is None

    def acquire(_url, start, end, target, _selector, _progress, _hls_only, _duration, _limit):
        assert _selector == "bv[height=360]"
        shutil.copyfile(source, target)
        return AcquiredSection(target, start, end)

    monkeypatch.setattr("streamscout.media.get_section", acquire)
    result = export_one("https://example.invalid/fixture", 0, 2000, 360,
                        tmp_path / "work", tmp_path / "out", source_has_audio=False)
    output = probe(result["path"])
    video = next(s for s in output["streams"] if s["codec_type"] == "video")
    assert all(stream["codec_type"] != "audio" for stream in output["streams"])
    assert video["sample_aspect_ratio"] == "1:1"
    assert (video["width"], video["height"]) == (640, 360)
    assert result["timings_ms"]["encoding"] >= 0
    assert result["timings_ms"]["range_retrieval"] >= 0
    assert result["timings_ms"]["source_probe"] >= 0
    assert result["file_observation"] is None
    sidecar = json.loads(Path(result["path"]).with_suffix(".json").read_text(encoding="utf-8"))
    assert "filename" not in sidecar["format"]
    assert (sidecar["encode_profile"], sidecar["encoder_preset"], sidecar["encoder_crf"]) == (
        "faster", "faster", 18,
    )


@pytest.mark.parametrize("timestamp_offset", [0, 11])
def test_export_trims_keyframe_preroll_and_keeps_source_frames(
    tmp_path, monkeypatch, timestamp_offset,
):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    source = tmp_path / "timecoded-source.mp4"
    acquired = tmp_path / "acquired.mp4"
    width, height, rate = 160, 90, 10
    frames = b"".join(
        bytes([16 + index]) * (width * height) + bytes([128]) * (width * height // 2)
        for index in range(120)
    )
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "yuv420p",
        "-video_size", f"{width}x{height}", "-framerate", str(rate), "-i", "pipe:0",
        "-c:v", "libx264", "-crf", "0", "-g", "30", "-bf", "0", str(source),
    ], input=frames, capture_output=True, check=True, timeout=45)
    input_source = source
    if timestamp_offset:
        input_source = tmp_path / "offset-source.mp4"
        subprocess.run([
            ffmpeg, "-v", "error", "-y", "-i", str(source), "-c", "copy",
            "-output_ts_offset", str(timestamp_offset), str(input_source),
        ], capture_output=True, check=True, timeout=30)
    # Match FFmpeg section copy with two seconds of tail context for exact trimming.
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-ss", "4.250", "-t", "5.500",
        "-i", str(input_source), "-c", "copy", str(acquired),
    ], capture_output=True, check=True, timeout=30)
    assert source_frame_rate(next(s for s in probe(acquired)["streams"]
                                  if s["codec_type"] == "video")) == rate

    def acquire(_url, start, end, target, _selector, _progress, _hls_only, _duration, _limit):
        shutil.copyfile(acquired, target)
        return AcquiredSection(target, start, end)

    monkeypatch.setattr("streamscout.media.get_section", acquire)
    result = export_one("https://example.invalid/fixture", 4250, 7750, 360,
                        tmp_path / "work", tmp_path / "out")
    output = probe(result["path"])
    video = next(s for s in output["streams"] if s["codec_type"] == "video")
    assert video["avg_frame_rate"] == "10/1"
    assert video["nb_frames"] == "35"
    assert output["format"]["duration"] == "3.500000"

    def decoded_values(path):
        decoded = subprocess.run([
            ffmpeg, "-v", "error", "-i", str(path), "-map", "0:v:0",
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ], capture_output=True, check=True, timeout=30).stdout
        pixels = np.frombuffer(decoded, dtype=np.uint8).reshape(-1, width * height)
        return pixels.mean(axis=1)

    source_values = decoded_values(source)
    output_values = decoded_values(result["path"])
    first_source_frame = int(np.argmin(abs(source_values - output_values[0])))
    last_source_frame = int(np.argmin(abs(source_values - output_values[-1])))
    assert (first_source_frame, last_source_frame) == (43, 77)


def test_rejects_known_short_acquisition():
    details = {"format": {"duration": "8.0"},
               "streams": [{"codec_type": "video", "duration": "8.0"}]}
    with pytest.raises(ScoutError) as error:
        validate_acquired_span(details, 10_000)
    assert error.value.code == "RANGE_UNSUPPORTED"
    assert "8.000s" in error.value.message
    assert "10.000s" in error.value.message


def test_export_rejects_unknown_encoder_profile_before_acquisition(tmp_path, monkeypatch):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))
    with pytest.raises(ScoutError) as error:
        export_one("https://example.invalid/fixture", 0, 2000, 360,
                   tmp_path / "work", tmp_path / "out", encode_profile="unsupported")
    assert error.value.code == "INVALID_ENCODER_PROFILE"
    assert not (tmp_path / "work").exists()


def test_rejects_acquisition_with_missing_start():
    details = {"format": {"duration": "10.0"},
               "streams": [{"codec_type": "video", "start_time": "0.200",
                            "duration": "10.0", "r_frame_rate": "30/1"}]}
    with pytest.raises(ScoutError) as error:
        validate_acquired_span(details, 10_000)
    assert error.value.code == "RANGE_UNSUPPORTED"


def test_rejects_acquisition_with_short_audio_tail():
    details = {"format": {"duration": "10.0"},
               "streams": [{"codec_type": "video", "duration": "10.0"},
                           {"codec_type": "audio", "duration": "8.0"}]}
    with pytest.raises(ScoutError) as error:
        validate_acquired_span(details, 10_000)
    assert error.value.code == "RANGE_UNSUPPORTED"


def test_export_keeps_audio_impulses_on_requested_timeline(tmp_path, monkeypatch):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    source = tmp_path / "audio-timecode.mp4"
    acquired = tmp_path / "audio-section.mp4"
    pcm = tmp_path / "impulses.f32"
    sample_rate = 48000
    audio = np.zeros(4 * sample_rate, dtype="<f4")
    length = int(0.08 * sample_rate)
    tone = 0.8 * np.sin(2 * np.pi * 1000 * np.arange(length) / sample_rate)
    for seconds in (1.5, 3.0):
        begin = int(seconds * sample_rate)
        audio[begin:begin + length] = tone
    pcm.write_bytes(audio.tobytes())
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=size=160x90:rate=10:duration=4",
        "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", str(pcm),
        "-c:v", "libx264", "-threads", "2", "-g", "10", "-bf", "0",
        "-c:a", "aac", "-b:a", "192k", "-t", "4", str(source),
    ], capture_output=True, check=True, timeout=30)
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-ss", "1.250", "-t", "2.500",
        "-i", str(source), "-c", "copy", str(acquired),
    ], capture_output=True, check=True, timeout=30)

    def acquire(_url, start, end, target, _selector, _progress, _hls_only, _duration, _limit):
        shutil.copyfile(acquired, target)
        return AcquiredSection(target, start, end)

    monkeypatch.setattr("streamscout.media.get_section", acquire)
    result = export_one("https://example.invalid/fixture", 1250, 3750, 360,
                        tmp_path / "work", tmp_path / "out")
    decoded = subprocess.run([
        ffmpeg, "-v", "error", "-i", result["path"], "-map", "0:a:0",
        "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "pipe:1",
    ], capture_output=True, check=True, timeout=30).stdout
    samples = np.frombuffer(decoded, dtype="<f4")
    for expected in (0.25, 1.75):
        center = int(expected * sample_rate)
        window = samples[center - 4800:center + 4800]
        assert np.max(np.abs(window)) > 0.3
        active = np.flatnonzero(np.abs(window) > 0.3)
        detected = (center - 4800 + int(active[0])) / sample_rate
        assert abs(detected - expected) < 0.100


def test_export_preserves_rational_nominal_frame_rate(tmp_path, monkeypatch):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    source = tmp_path / "rational-fps.mp4"
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=size=160x90:rate=30000/1001:duration=2",
        "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", str(source),
    ], capture_output=True, check=True, timeout=30)

    def acquire(_url, start, end, target, _selector, _progress, _hls_only, _duration, _limit):
        shutil.copyfile(source, target)
        return AcquiredSection(target, start, end)

    monkeypatch.setattr("streamscout.media.get_section", acquire)
    result = export_one("https://example.invalid/fixture", 0, 2000, 360,
                        tmp_path / "work", tmp_path / "out", encode_profile="standard")
    video = next(s for s in probe(result["path"])["streams"] if s["codec_type"] == "video")
    assert video["avg_frame_rate"] == "30000/1001"
    assert video["nb_frames"] == "60"
    sidecar = json.loads(Path(result["path"]).with_suffix(".json").read_text(encoding="utf-8"))
    assert sidecar["frame_rate"] == "30000/1001"
    assert (sidecar["encode_profile"], sidecar["encoder_preset"], sidecar["encoder_crf"]) == (
        "standard", "fast", 20,
    )
    assert sidecar["frame_rate_origin"] == "source_nominal"
    assert sidecar["timestamp_mapping"] == {
        "source_origin_ms": 0,
        "local_origin_ms": 0,
        "retrieval_end_ms": 2000,
        "basis": "ffmpeg_section_seek",
        "source_continuity_verified": False,
    }
