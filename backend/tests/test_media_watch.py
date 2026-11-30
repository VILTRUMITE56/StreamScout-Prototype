import os
import subprocess
import sys
import threading
from contextlib import nullcontext
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from streamscout.errors import ScoutError
from streamscout.media import (
    FFMPEG_HTTP_RECONNECT,
    FileObservation,
    classify_retrieval_failure,
    controlled_ytdlp_args,
    get_section,
    require_tools,
    run,
    run_ffmpeg_with_progress,
    run_with_output_watch,
    verify_cfr_packets,
)


@pytest.fixture
def successful_proxy(monkeypatch):
    proxy = SimpleNamespace(url="http://127.0.0.1:9999", received_bytes=1_000_000)
    monkeypatch.setattr("streamscout.media.guarded_proxy", lambda _limit: nullcontext(proxy))


def test_output_watch_accepts_data_and_stops_idle_process(tmp_path: Path):
    target = tmp_path / "source.mp4"
    write = [sys.executable, "-c",
             "import sys; from pathlib import Path; Path(sys.argv[1]).write_bytes(b'data')",
             str(target)]
    observation = run_with_output_watch(write, 10, target, "RANGE_UNSUPPORTED", idle_seconds=2)
    assert target.read_bytes() == b"data"
    assert observation.peak_temp_bytes == 4
    assert observation.first_growth_ms is not None
    assert observation.growth_window_ms is not None

    with pytest.raises(ScoutError) as error:
        run_with_output_watch([sys.executable, "-c", "import time; time.sleep(5)"],
                              10, tmp_path / "idle.mp4", "RANGE_UNSUPPORTED", idle_seconds=1)
    assert error.value.code == "NETWORK_TIMEOUT"


def test_decode_runner_bounds_child_logs_without_exposing_them():
    command = [sys.executable, "-c",
               "import sys; sys.stderr.buffer.write(b'secret=' + b'x' * 2000000)"]
    with pytest.raises(ScoutError) as error:
        run(command, 10, "OUTPUT_VALIDATION_FAILED")
    assert error.value.code == "OUTPUT_VALIDATION_FAILED"
    assert "secret=" not in error.value.message


def test_output_watch_stops_when_temporary_file_exceeds_limit(tmp_path: Path):
    target = tmp_path / "analysis-audio"
    output = tmp_path / "analysis-audio.mp4.part"
    command = [sys.executable, "-c",
               "import sys,time; from pathlib import Path; Path(sys.argv[1]).write_bytes(b'x' * 4096); time.sleep(10)",
               str(output)]
    with pytest.raises(ScoutError) as error:
        run_with_output_watch(command, 20, target, "NO_AUDIO", max_bytes=1024)
    assert error.value.code == "SCRATCH_LIMIT"


@pytest.mark.parametrize("stage", ["retrieval", "encoding"])
def test_cancel_stops_active_media_child(tmp_path: Path, stage: str, monkeypatch):
    cancel = threading.Event()
    captured = []
    original_popen = subprocess.Popen

    def track_process(*args, **kwargs):
        process = original_popen(*args, **kwargs)
        captured.append(process)
        return process

    monkeypatch.setattr("streamscout.media.subprocess.Popen", track_process)
    command = [sys.executable, "-c", "import time; time.sleep(10)"]
    timer = threading.Timer(0.2, cancel.set)
    timer.start()
    try:
        with pytest.raises(ScoutError) as error:
            if stage == "retrieval":
                run_with_output_watch(command, 15, tmp_path / "source.mp4",
                                      "RANGE_UNSUPPORTED", cancel=cancel)
            else:
                run_ffmpeg_with_progress(command, 1000, 15, "ENCODE_FAILED", cancel=cancel)
        assert error.value.code == "CANCELLED"
        assert captured and captured[0].poll() is not None
    finally:
        timer.cancel()
        if captured and captured[0].poll() is None:
            captured[0].kill()
            captured[0].wait(timeout=5)


def test_cancel_stops_frame_timestamp_validation(tmp_path: Path, monkeypatch):
    cancel = threading.Event()
    child = []
    original_popen = subprocess.Popen
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))

    def stalled_probe(_args, **kwargs):
        process = original_popen([sys.executable, "-c", "import time; time.sleep(10)"], **kwargs)
        child.append(process)
        return process

    monkeypatch.setattr("streamscout.media.subprocess.Popen", stalled_probe)
    timer = threading.Timer(0.2, cancel.set)
    timer.start()
    try:
        with pytest.raises(ScoutError) as error:
            verify_cfr_packets(tmp_path / "unused.mp4", 1000, Fraction(30, 1), cancel=cancel)
        assert error.value.code == "CANCELLED"
        assert child and child[0].poll() is not None
    finally:
        timer.cancel()
        if child and child[0].poll() is None:
            child[0].kill()
            child[0].wait(timeout=5)


def test_output_watch_rejects_excessive_child_log_without_leaking_it(tmp_path: Path):
    target = tmp_path / "source.mp4"
    command = [sys.executable, "-c",
               "import sys; sys.stdout.buffer.write(b'secret=' + b'x' * 5000000)"]
    with pytest.raises(ScoutError) as error:
        run_with_output_watch(command, 10, target, "RANGE_UNSUPPORTED")
    assert error.value.code == "SOURCE_UNAVAILABLE"
    assert "secret=" not in error.value.message


def test_encoder_stops_when_output_exceeds_planned_allowance(tmp_path: Path):
    output = tmp_path / "staging.mp4"
    command = [sys.executable, "-c",
               ("import sys,time; from pathlib import Path; "
                "Path(sys.argv[1]).write_bytes(b'x'*2048); time.sleep(10)"), str(output)]
    with pytest.raises(ScoutError) as error:
        run_ffmpeg_with_progress(command, 1000, 20, "ENCODE_FAILED",
                                 output_path=output, output_limit=1024)
    assert error.value.code == "INSUFFICIENT_STORAGE"


@pytest.mark.skipif(os.name != "nt", reason="Windows trusted binary roots")
def test_media_tools_reject_path_binary_outside_supported_roots(tmp_path: Path, monkeypatch):
    rogue = tmp_path / "ffmpeg.exe"
    rogue.write_bytes(b"not an executable")
    monkeypatch.setattr("streamscout.media.shutil.which", lambda _name: str(rogue))
    with pytest.raises(ScoutError) as error:
        require_tools()
    assert error.value.code == "DEPENDENCY_MISSING"


@pytest.mark.skipif(os.name != "nt", reason="Windows trusted binary roots")
def test_ytdlp_disables_untrusted_javascript_runtime(tmp_path: Path, monkeypatch):
    rogue = tmp_path / "deno.exe"
    rogue.write_bytes(b"not an executable")
    monkeypatch.setattr("streamscout.media.shutil.which", lambda _name: str(rogue))
    flags = controlled_ytdlp_args()
    assert "--no-plugin-dirs" in flags
    assert "--no-js-runtimes" in flags
    assert "--js-runtimes" not in flags


@pytest.mark.parametrize("message,code", [
    (b"HTTP error 403 Forbidden", "SOURCE_UNAVAILABLE"),
    (b"HTTP error 429 Too Many Requests", "SOURCE_RATE_LIMITED"),
    (b"Server returned 503 Service Unavailable", "SOURCE_SERVER_ERROR"),
    (b"Connection reset by peer", "NETWORK_TIMEOUT"),
    (b"Invalid data found when processing input", "RANGE_UNSUPPORTED"),
])
def test_retrieval_errors_are_classified_without_exposing_source_urls(message, code):
    error = classify_retrieval_failure(
        b"https://cdn.example/private?token=secret\n" + message, "RANGE_UNSUPPORTED")
    assert error.code == code
    assert "token=secret" not in error.message


def test_output_watch_classifies_child_failure(tmp_path: Path):
    target = tmp_path / "source.mp4"
    command = [sys.executable, "-c",
               "import sys; sys.stderr.write('HTTP error 503 Service Unavailable\\n'); sys.exit(1)"]
    with pytest.raises(ScoutError) as error:
        run_with_output_watch(command, 10, target, "RANGE_UNSUPPORTED", idle_seconds=2)
    assert error.value.code == "SOURCE_SERVER_ERROR"


def test_range_rejects_media_that_bypasses_guarded_transport(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))

    def bypass(_args, _timeout, target, _code, progress=None, max_bytes=None):
        target.write_bytes(b"x" * 200_000)

    monkeypatch.setattr("streamscout.media.run_with_output_watch", bypass)
    target = tmp_path / "source.mp4"
    with pytest.raises(ScoutError) as error:
        get_section("https://www.twitch.tv/videos/12345", 1000, 3000,
                    target, "bv*+ba/b", max_bytes=1_000_000)
    assert error.value.code == "RANGE_UNSUPPORTED"
    assert not target.exists()


def test_range_removes_all_temp_files_when_retrieval_returns_multiple_media(
    tmp_path: Path, monkeypatch, successful_proxy,
):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))

    def ambiguous(_args, _timeout, target, _code, progress=None, max_bytes=None):
        target.write_bytes(b"first")
        target.with_suffix(".mkv").write_bytes(b"second")
        target.with_suffix(".part").write_bytes(b"partial")

    monkeypatch.setattr("streamscout.media.run_with_output_watch", ambiguous)
    target = tmp_path / "source.mp4"
    with pytest.raises(ScoutError) as error:
        get_section("https://www.twitch.tv/videos/12345", 1000, 3000,
                    target, "bv*+ba/b")
    assert error.value.code == "RANGE_UNSUPPORTED"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("hls_only", [False, True])
def test_range_retry_only_before_any_temp_file_growth(
    tmp_path: Path, monkeypatch, hls_only, successful_proxy,
):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))
    monkeypatch.setattr("streamscout.media.time.sleep", lambda _seconds: None)
    calls = []

    def fail_then_succeed(args, _timeout, target, _code, progress=None, max_bytes=None):
        calls.append(args)
        if len(calls) == 1:
            raise ScoutError("SOURCE_SERVER_ERROR", "The source server interrupted media retrieval.")
        target.write_bytes(b"complete fixture")

    monkeypatch.setattr("streamscout.media.run_with_output_watch", fail_then_succeed)
    target = tmp_path / "source.mp4"
    result = get_section("https://www.twitch.tv/videos/12345", 1000, 3000,
                         target, "bv*+ba/b", hls_only=hls_only)
    assert result.path == target
    assert len(calls) == 2
    def without_proxy(args):
        index = args.index("--proxy")
        return args[:index] + args[index + 2:]

    assert without_proxy(calls[0]) == without_proxy(calls[1])
    downloader_args = calls[0][calls[0].index("--downloader-args") + 1]
    assert "--no-plugin-dirs" in calls[0]
    assert downloader_args.startswith(FFMPEG_HTTP_RECONNECT)
    assert "-protocol_whitelist https,http,tcp,tls,crypto,httpproxy" in downloader_args
    assert ("-seg_max_retry 2" in downloader_args) == hls_only


@pytest.mark.parametrize("code,written,expected_calls", [
    ("SOURCE_SERVER_ERROR", b"partial", 1),
    ("SOURCE_UNAVAILABLE", b"", 1),
    ("SOURCE_RATE_LIMITED", b"", 1),
])
def test_range_does_not_restart_after_progress_or_permanent_failure(
    tmp_path: Path, monkeypatch, code, written, expected_calls, successful_proxy,
):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))
    calls = []

    def fail(_args, _timeout, target, _code, progress=None, max_bytes=None):
        calls.append(1)
        if written:
            target.write_bytes(written)
        raise ScoutError(code, "The selected media operation failed.")

    monkeypatch.setattr("streamscout.media.run_with_output_watch", fail)
    target = tmp_path / "source.mp4"
    with pytest.raises(ScoutError) as error:
        get_section("https://www.twitch.tv/videos/12345", 1000, 3000,
                    target, "bv*+ba/b")
    assert len(calls) == expected_calls
    assert error.value.code == code
    assert not target.exists()
    if written:
        assert "cannot be resumed" in error.value.message


@pytest.mark.parametrize("source_duration,expected_end", [
    (10_000, 5_000),
    (4_000, 4_000),
    (3_000, 3_000),
    (None, 3_000),
])
def test_range_fetches_bounded_tail_context_when_source_duration_is_known(
    tmp_path: Path, monkeypatch, source_duration, expected_end, successful_proxy,
):
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))
    calls = []

    def succeed(args, _timeout, target, _code, progress=None, max_bytes=None):
        calls.append((args, max_bytes))
        target.write_bytes(b"fixture")
        return FileObservation(100, 50, 10, 7)

    monkeypatch.setattr("streamscout.media.run_with_output_watch", succeed)
    result = get_section("https://www.twitch.tv/videos/12345", 1000, 3000,
                         tmp_path / "source.mp4", "bv*+ba/b",
                         source_duration_ms=source_duration, max_bytes=12)
    args, limit = calls[0]
    section = args[args.index("--download-sections") + 1]
    assert section == f"*1.000-{expected_end / 1000:.3f}"
    assert limit == 12
    assert result.source_end_ms == 3000
    assert result.retrieval_end_ms == expected_end
    assert result.file_observation == FileObservation(100, 50, 10, 7)


def test_hls_segment_retry_recovers_one_transient_server_error(tmp_path: Path):
    try:
        ffmpeg, _ = require_tools()
    except ScoutError:
        pytest.skip("FFmpeg is not installed")
    segment = tmp_path / "segment.ts"
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=size=160x90:rate=10:duration=2", "-c:v", "libx264",
        "-threads", "2", "-f", "mpegts", str(segment),
    ], capture_output=True, check=True, timeout=20)
    payload = segment.read_bytes()
    playlist = (b"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n"
                b"#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:2.0,\nsegment.ts\n#EXT-X-ENDLIST\n")
    requests = {"segment": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path.endswith(".m3u8"):
                body, content_type = playlist, "application/vnd.apple.mpegurl"
            elif self.path.endswith("segment.ts"):
                requests["segment"] += 1
                if requests["segment"] == 1:
                    self.send_response(503)
                    self.end_headers()
                    return
                body, content_type = payload, "video/mp2t"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        output = tmp_path / "result.mp4"
        subprocess.run([
            ffmpeg, "-v", "error", "-y", "-seg_max_retry", "2", "-i",
            f"http://127.0.0.1:{server.server_port}/stream.m3u8",
            "-c", "copy", str(output),
        ], capture_output=True, check=True, timeout=30)
        assert requests["segment"] == 2
        assert output.stat().st_size > 0
    finally:
        server.shutdown()
        server.server_close()
