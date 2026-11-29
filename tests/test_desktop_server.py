import json
import os
import subprocess
import sys
import threading
import queue
from pathlib import Path

import httpx
import pytest


@pytest.mark.parametrize("shutdown", ["command", "eof"])
def test_desktop_backend_token_static_and_shutdown(tmp_path, shutdown):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "ECHOTRACE_DESKTOP_TOKEN": "fictional-test-token-1234567890", "PYTHONUTF8": "1"}
    process = subprocess.Popen([sys.executable, "-m", "echotrace.desktop_server", "--data-dir", str(tmp_path / "用户数据")],
                               cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8")
    lines = queue.Queue()
    def read():
        for line in process.stdout:
            lines.put(line)
        lines.put(None)
    threading.Thread(target=read, daemon=True).start()
    try:
        line = lines.get(timeout=25)
        assert line, process.stderr.read()
        ready = json.loads(line)
        assert ready["event"] == "ready" and ready["port"] > 0
        base = f"http://127.0.0.1:{ready['port']}"
        with httpx.Client(base_url=base, trust_env=False) as client:
            assert client.get("/api/health").status_code == 401
            client.headers["X-EchoTrace-Desktop"] = env["ECHOTRACE_DESKTOP_TOKEN"]
            assert client.get("/api/health").json()["data"]["status"] == "ok"
            assert client.get("/").status_code == 200
            assert client.get("/api/contacts").json()["data"] == []
            assert client.get("/api/health", headers={"Origin": "https://external.invalid"}).status_code == 403
        if shutdown == "command":
            process.stdin.write("shutdown\n")
            process.stdin.flush()
        else:
            process.stdin.close()
        assert process.wait(timeout=20) == 0
        assert (tmp_path / "用户数据" / "echotrace.db").exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def test_parent_eof_bounds_stalled_lifespan(tmp_path):
    """A crashed parent must not leave a blocked backend locking the database."""
    code = '''
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
import echotrace.app
import echotrace.desktop_server as desktop
@asynccontextmanager
async def lifespan(app):
    yield
    await asyncio.sleep(60)
echotrace.app.create_app = lambda root: FastAPI(lifespan=lifespan)
desktop.SHUTDOWN_TIMEOUT = 1
desktop.main()
'''
    env = {**os.environ, 'ECHOTRACE_DESKTOP_TOKEN': 'fictional-test-token-1234567890'}
    process = subprocess.Popen([sys.executable, '-c', code, '--data-dir', str(tmp_path)],
                               env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = process.communicate(timeout=20)
        assert process.returncode == 1, (stdout, stderr)
        assert b'shutdown deadline reached' in stderr
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
