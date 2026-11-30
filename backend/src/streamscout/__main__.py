import argparse
import secrets
import sys
import threading
import webbrowser

from streamscout.diagnostics import collect
from streamscout.errors import ScoutError
from streamscout.storage.config import select_storage_roots
from streamscout.storage.instance_lock import single_instance


def main():
    parser = argparse.ArgumentParser(prog="streamscout")
    parser.add_argument("command", choices=["doctor", "serve"])
    parser.add_argument("--port", type=int, default=8765, help="Loopback port for serve")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.command == "doctor":
        import json
        print(json.dumps(collect(), indent=2))
        return
    import uvicorn

    from streamscout.api.app import create_app
    work, output, warnings = select_storage_roots()
    for warning in warnings:
        print(warning, flush=True)
    with single_instance(output):
        token = secrets.token_urlsafe(32)
        app = create_app(work, output, token=token, port=args.port)
        address = f"http://127.0.0.1:{args.port}/"

        class LocalServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets=sockets)
                if self.started:
                    print(f"Open {address}", flush=True)
                    if not args.no_browser:
                        threading.Thread(target=webbrowser.open, args=(address,), daemon=True).start()

        server = LocalServer(uvicorn.Config(app, host="127.0.0.1", port=args.port,
                                           workers=1, access_log=False))
        server.run()
        if not server.started:
            raise ScoutError("STARTUP_FAILED", "The local server did not start.", 503)


if __name__ == "__main__":
    try:
        main()
    except ScoutError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        raise SystemExit(1) from None
