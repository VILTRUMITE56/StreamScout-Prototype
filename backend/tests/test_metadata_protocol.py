import json
import sys
import threading
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from streamscout.sources.metadata import inspect_source
from streamscout.sources.urls import normalize_source


@pytest.mark.parametrize("protocols,hls_only", [
    (["m3u8_native", "m3u8_native"], True),
    (["m3u8_native", "https"], False),
])
def test_hls_only_requires_every_playable_format_to_use_hls(monkeypatch, protocols, hls_only):
    source = normalize_source("https://www.twitch.tv/videos/12345")
    payload = {
        "id": "12345", "duration": 60, "formats": [
            {"vcodec": "h264", "acodec": "aac", "height": 360, "protocol": protocols[0]},
            {"vcodec": "none", "acodec": "aac", "protocol": protocols[1]},
            {"vcodec": "none", "acodec": "none", "protocol": "mhtml"},
        ],
    }
    monkeypatch.setattr("streamscout.sources.metadata.find_media_tools", lambda: None)
    monkeypatch.setattr("streamscout.sources.metadata.guarded_proxy",
                        lambda _limit: nullcontext(SimpleNamespace(
                            url="http://127.0.0.1:9999", received_bytes=1)))
    def fake_metadata(args):
        assert "--no-plugin-dirs" in args
        return 0, json.dumps(payload).encode(), b""

    monkeypatch.setattr("streamscout.sources.metadata.run_bounded_metadata", fake_metadata)
    assert inspect_source(source)["hls_only"] is hls_only


def test_metadata_capture_rejects_oversize_without_retaining_it():
    from streamscout.errors import ScoutError
    from streamscout.sources.metadata import run_bounded_metadata

    command = [sys.executable, "-c", "import sys; sys.stdout.write('x' * 4096)"]
    with pytest.raises(ScoutError) as error:
        run_bounded_metadata(command, timeout=5, output_limit=1024)
    assert error.value.code == "SOURCE_UNAVAILABLE"
    assert "excessive metadata" in error.value.message


def test_metadata_cancel_stops_active_extractor():
    from streamscout.errors import ScoutError
    from streamscout.sources.metadata import run_bounded_metadata

    cancel = threading.Event()
    timer = threading.Timer(0.2, cancel.set)
    timer.start()
    try:
        with pytest.raises(ScoutError) as error:
            run_bounded_metadata([sys.executable, "-c", "import time; time.sleep(10)"],
                                 timeout=15, cancel=cancel)
        assert error.value.code == "CANCELLED"
    finally:
        timer.cancel()


def test_inspection_rejects_success_without_guarded_network_traffic(monkeypatch):
    from streamscout.errors import ScoutError

    source = normalize_source("https://youtu.be/abcdefghijk")
    monkeypatch.setattr("streamscout.sources.metadata.find_media_tools", lambda: None)
    monkeypatch.setattr("streamscout.sources.metadata.guarded_proxy",
                        lambda _limit: nullcontext(SimpleNamespace(
                            url="http://127.0.0.1:9999", received_bytes=0)))
    monkeypatch.setattr("streamscout.sources.metadata.run_bounded_metadata",
                        lambda *_args, **_kwargs: (0, b"{}", b""))
    with pytest.raises(ScoutError) as error:
        inspect_source(source)
    assert error.value.code == "SOURCE_UNAVAILABLE"


def test_bad_local_certificate_has_actionable_safe_error(monkeypatch):
    from streamscout.errors import ScoutError

    monkeypatch.setattr("streamscout.sources.metadata.find_media_tools", lambda: None)
    monkeypatch.setattr("streamscout.sources.metadata.run_bounded_metadata",
                        lambda *_args, **_kwargs: (
                            1, b"", b"ERROR: [X509: NO_CERTIFICATE_OR_CRL_FOUND] https://private.example/token"))
    with pytest.raises(ScoutError) as error:
        inspect_source(normalize_source("https://youtu.be/abcdefghijk"))
    assert error.value.code == "LOCAL_CERTIFICATE_ERROR"
    assert "private.example" not in error.value.message
