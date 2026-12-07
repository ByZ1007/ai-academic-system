"""Start the local full-stack application with one Python process."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from urllib.request import build_opener, ProxyHandler
import webbrowser

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
URL = "http://127.0.0.1:1040/"
STOP = ROOT / ".stop-request"
OWNER = ROOT / ".server-pid"


def ready():
    local = build_opener(ProxyHandler({}))
    try:
        with local.open(URL + "api/health", timeout=1) as response:
            if json.load(response).get("service") != "AI 科研辅助系统":
                return False
        with local.open(URL, timeout=1) as response:
            return b'id="root"' in response.read(8192)
    except (OSError, ValueError):
        return False


def prepare_frontend():
    if (FRONTEND / "dist/index.html").is_file():
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Missing frontend/dist. Install Node.js 24 with npm, or use the release ZIP.")
    if not (FRONTEND / "node_modules/vite").is_dir():
        subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)


async def serve(open_browser):
    import uvicorn
    from backend.main import app

    prepare_frontend()
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=1040, timeout_graceful_shutdown=8,
    ))
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 1040))
        except OSError:
            if not ready():
                raise SystemExit("Port 1040 is occupied. Please check the running service.")
            print("Already running:", URL)
            if open_browser:
                webbrowser.open(URL)
            return
        task = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started:
            if task.done():
                await task
                raise SystemExit("Server startup failed.")
            await asyncio.sleep(0.1)
        if not await asyncio.to_thread(ready):
            server.should_exit = True
            await task
            raise SystemExit("Local health check failed. Check frontend/dist and backend logs.")
        STOP.unlink(missing_ok=True)
        OWNER.write_text(str(os.getpid()), encoding="ascii")
        try:
            print("Ready:", URL, "  Keep this window open. Ctrl+C to stop.", flush=True)
            if open_browser:
                await asyncio.to_thread(webbrowser.open, URL)
            while not task.done():
                if STOP.exists():
                    server.should_exit = True
                    break
                await asyncio.sleep(0.4)
            await task
        finally:
            STOP.unlink(missing_ok=True)
            OWNER.unlink(missing_ok=True)


def stop():
    if not OWNER.exists():
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(("127.0.0.1", 1040)) == 0:
                raise SystemExit("Port 1040 is in use. Stop that service from its own terminal.")
        print("Local service is not running.")
        return

    # The launcher checks this project-local file independently of HTTP health.
    STOP.touch()
    deadline = time.monotonic() + 15
    while OWNER.exists():
        if time.monotonic() >= deadline:
            raise SystemExit("Shutdown was not confirmed. Check the server window.")
        time.sleep(0.1)
    print("Local service stopped.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if args.stop:
        stop()
    else:
        try:
            asyncio.run(serve(not args.no_browser))
        except KeyboardInterrupt:
            pass
