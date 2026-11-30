import socket
import sys
from urllib.parse import urlsplit

import pytest

from streamscout.sources.metadata import run_bounded_metadata
from streamscout.sources.safe_proxy import guarded_proxy


@pytest.mark.parametrize("payload", [
    b"CONNECT 127.0.0.1:443 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
    b"CONNECT 10.0.0.1:443 HTTP/1.1\r\nHost: 10.0.0.1\r\n\r\n",
    b"CONNECT example.com:80 HTTP/1.1\r\nHost: example.com\r\n\r\n",
    b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n",
])
def test_proxy_refuses_private_or_plain_http_destinations(payload):
    with guarded_proxy(100_000) as proxy:
        address = urlsplit(proxy.url)
        with socket.create_connection((address.hostname, address.port), timeout=5) as connection:
            connection.sendall(payload)
            response = connection.recv(1024)
    assert b"403 Forbidden" in response


def test_proxy_byte_budget_is_shared_across_connections():
    from streamscout.sources.safe_proxy import _ProxyServer

    server = _ProxyServer(10)
    try:
        assert server.accept_bytes(6)
        assert not server.accept_bytes(5)
    finally:
        server.server_close()


def test_proxy_rejects_public_name_resolving_to_private_address(monkeypatch):
    monkeypatch.setattr("streamscout.sources.safe_proxy.socket.getaddrinfo",
                        lambda *_args, **_kwargs: [
                            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    with guarded_proxy(100_000) as proxy:
        address = urlsplit(proxy.url)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            connection.settimeout(5)
            connection.connect((address.hostname, address.port))
            connection.sendall(b"CONNECT public.example:443 HTTP/1.1\r\n\r\n")
            response = connection.recv(1024)
    assert b"403 Forbidden" in response


def test_extractor_child_cannot_inherit_proxy_bypass(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("HTTPS_PROXY", "http://outside.example:8080")
    command = [sys.executable, "-c",
               "import os; print(os.environ.get('NO_PROXY'), os.environ.get('HTTPS_PROXY'))",
               "--proxy", "http://127.0.0.1:54321"]
    status, output, _ = run_bounded_metadata(command, timeout=5)
    assert status == 0
    assert output.strip() == b"http://127.0.0.1:54321"


def test_guarded_child_cannot_reach_private_fragment_url(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "*")
    with socket.socket() as private_server:
        private_server.bind(("127.0.0.1", 0))
        private_server.listen()
        private_server.settimeout(0.5)
        private_url = f"https://127.0.0.1:{private_server.getsockname()[1]}/fragment.ts"
        with guarded_proxy(100_000) as proxy:
            command = [sys.executable, "-c",
                       "import sys,urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)",
                       private_url, "--proxy", proxy.url]
            status, _, error = run_bounded_metadata(command, timeout=5)
        assert status != 0
        assert b"403 Forbidden" in error
        assert proxy.received_bytes == 0
        with pytest.raises(TimeoutError):
            private_server.accept()
