"""Private loopback server owned by the Electron parent process."""
import argparse
import hmac
import json
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

SHUTDOWN_TIMEOUT = 25

class DesktopAuth:
    def __init__(self, app, token):
        self.app, self.token = app, token.encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            value = dict(scope.get("headers", [])).get(b"x-echotrace-desktop", b"")
            if not hmac.compare_digest(value, self.token):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
                    await send({"type": "http.response.body", "body": b'{"ok":false,"error":{"code":"DESKTOP_AUTH","message":"Desktop session required"}}'})
                return
        await self.app(scope, receive, send)


def lock_data(root):
    """Prevent two packaged backends from changing the same job database."""
    handle = (root / ".desktop.lock").open("a+b")
    handle.seek(0)
    if os.name == "nt":
        import msvcrt
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            raise RuntimeError("此数据目录已由另一个 EchoTrace 桌面进程使用。") from None
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def main():
    parser = argparse.ArgumentParser(description="EchoTrace desktop backend")
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.pop("ECHOTRACE_DESKTOP_TOKEN", "")
    if len(token) < 24 or not token.isascii():
        raise SystemExit("Desktop session token is missing.")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    root = args.data_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    data_lock = lock_data(root)
    from echotrace.app import create_app
    application = create_app(root)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]

    class DesktopServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started:
                print(json.dumps({"event": "ready", "port": port}), flush=True)

    server = DesktopServer(uvicorn.Config(DesktopAuth(application, token), host="127.0.0.1", port=port,
                                          log_level="warning", access_log=False, loop="asyncio", http="h11",
                                          ws="websockets", timeout_graceful_shutdown=15))

    shutdown_complete = threading.Event()

    def parent_commands():
        for line in sys.stdin:
            if line.strip() == "shutdown":
                break
        # A dead parent closes the pipe; never leave a model job orphaned.
        server.should_exit = True
        # Uvicorn's timeout does not bound application lifespan/thread shutdown.
        # Keep a deadline even if the Electron parent has already crashed.
        if not shutdown_complete.wait(SHUTDOWN_TIMEOUT):
            print('Desktop backend shutdown deadline reached.', file=sys.stderr, flush=True)
            os._exit(1)

    threading.Thread(target=parent_commands, daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
        data_lock.close()
        shutdown_complete.set()


if __name__ == "__main__":
    main()
