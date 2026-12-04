"""启动入口：起 uvicorn，自动打开浏览器。可双击 启动.bat 运行。"""
import argparse
import os
import socket
import sys
import threading
import time
import webbrowser

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="ignore")
        sys.stderr.reconfigure(encoding="utf-8", errors="ignore")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app import api, store  # noqa: E402
from app.manager import TaskManager  # noqa: E402

WEB_DIR = os.path.join(HERE, "web")


def create_app() -> FastAPI:
    store.init_db()
    app = FastAPI(title="SoundFerry 音渡", docs_url=None, redoc_url=None)
    api.bind(TaskManager())
    app.include_router(api.router)

    app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")

    @app.get("/")
    async def index():
        return FileResponse(os.path.join(WEB_DIR, "index.html"))

    @app.get("/favicon.ico")
    async def favicon():
        p = os.path.join(WEB_DIR, "favicon.ico")
        if os.path.exists(p):
            return FileResponse(p)
        return FileResponse(os.path.join(WEB_DIR, "index.html"))

    return app


def free_port(preferred: int = 8765) -> int:
    for port in (preferred, 8766, 8767, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return 0


def main():
    parser = argparse.ArgumentParser(description="SoundFerry 音渡")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    port = args.port or free_port()
    url = f"http://127.0.0.1:{port}"
    print("=" * 54)
    print("  音渡 SoundFerry  ·  视频音频提取与格式转换")
    print(f"  服务地址: {url}")
    print("  关闭本窗口即停止服务")
    print("=" * 54)

    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
