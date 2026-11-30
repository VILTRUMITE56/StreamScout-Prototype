"""Loopback CONNECT proxy that rejects private destinations and bounds ingress."""

import ipaddress
import os
import select
import socket
import socketserver
import threading
from contextlib import contextmanager
from urllib.parse import urlsplit


def guarded_child_env(args: list[str]) -> dict[str, str] | None:
    """Force every extractor subprocess and its descendants onto its explicit proxy."""
    try:
        proxy_url = args[args.index("--proxy") + 1]
    except (ValueError, IndexError):
        return None
    if not proxy_url.startswith("http://127.0.0.1:"):
        raise ValueError("Expected a loopback StreamScout proxy")
    env = {key: value for key, value in os.environ.items()
           if key.lower() not in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}}
    env.update({"HTTP_PROXY": proxy_url, "HTTPS_PROXY": proxy_url,
                "ALL_PROXY": proxy_url, "NO_PROXY": ""})
    return env


class _ProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False
    request_queue_size = 16

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self.received_bytes = 0
        self.guard = threading.Lock()
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(("127.0.0.1", 0), _ProxyHandler)

    def accept_bytes(self, count: int) -> bool:
        with self.guard:
            self.received_bytes += count
            return self.received_bytes <= self.max_bytes

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _ProxyHandler(socketserver.StreamRequestHandler):
    def _reply(self, status: bytes) -> None:
        self.wfile.write(b"HTTP/1.1 " + status + b"\r\nConnection: close\r\n\r\n")
        self.wfile.flush()

    def handle(self) -> None:
        server: _ProxyServer = self.server
        if not server.slots.acquire(blocking=False):
            self._reply(b"503 Busy")
            return
        try:
            self.connection.settimeout(15)
            first = self.rfile.readline(8193)
            if len(first) > 8192 or not first.endswith(b"\r\n"):
                self._reply(b"400 Bad Request")
                return
            parts = first.strip().split(b" ")
            if len(parts) != 3 or parts[0] != b"CONNECT" or parts[2] != b"HTTP/1.1":
                self._reply(b"403 Forbidden")
                return
            headers_size = 0
            while True:
                line = self.rfile.readline(8193)
                headers_size += len(line)
                if len(line) > 8192 or headers_size > 16_384 or not line:
                    self._reply(b"400 Bad Request")
                    return
                if line == b"\r\n":
                    break
            try:
                authority = parts[1].decode("ascii")
                target = urlsplit("https://" + authority)
                host = target.hostname
                if (not host or target.port != 443 or target.username or target.password
                        or target.path or target.query or target.fragment):
                    raise ValueError("Invalid CONNECT authority")
                addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
                if not addresses or any(not ipaddress.ip_address(entry[4][0]).is_global
                                        for entry in addresses):
                    raise ValueError("Private or unresolved destination")
            except (UnicodeError, ValueError, OSError):
                self._reply(b"403 Forbidden")
                return
            upstream = None
            for family, socktype, proto, _, address in addresses:
                try:
                    upstream = socket.socket(family, socktype, proto)
                    upstream.settimeout(15)
                    upstream.connect(address)
                    break
                except OSError:
                    if upstream is not None:
                        upstream.close()
                    upstream = None
            if upstream is None:
                self._reply(b"502 Bad Gateway")
                return
            with upstream:
                self._reply(b"200 Connection Established")
                self.connection.settimeout(None)
                upstream.settimeout(None)
                while True:
                    readable, _, _ = select.select([self.connection, upstream], [], [], 90)
                    if not readable:
                        return
                    for source in readable:
                        data = source.recv(65_536)
                        if not data:
                            return
                        if source is upstream and not server.accept_bytes(len(data)):
                            return
                        (upstream if source is self.connection else self.connection).sendall(data)
        except (OSError, TimeoutError):
            return
        finally:
            server.slots.release()


@contextmanager
def guarded_proxy(max_bytes: int):
    """Yield a short-lived HTTP proxy URL for one controlled media operation."""
    server = _ProxyServer(max_bytes)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
