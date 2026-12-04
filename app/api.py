"""HTTP 接口层：全部本地 127.0.0.1，前端与将来的小程序可复用同一套 API。"""
import asyncio
import os
import subprocess
import sys

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import store
from .core import formats, resolver
from .core.errors import classify
from .manager import TaskManager

router = APIRouter(prefix="/api")
manager: TaskManager = None  # main 启动时注入


def bind(m: TaskManager):
    global manager
    manager = m


class ProbeIn(BaseModel):
    url: str


class TaskIn(BaseModel):
    url: str = ""
    format: str = "m4a"
    format_id: str | None = None
    meta: dict | None = None


class BatchIn(BaseModel):
    urls: list[str]
    format: str = "m4a"


class SettingsIn(BaseModel):
    output_dir: str | None = None
    cookies_browser: str | None = None
    cookies_file: str | None = None
    browser_bridge: bool | None = None
    browser_exe: str | None = None
    concurrency: int | None = None
    keep_source: bool | None = None


class OpenIn(BaseModel):
    task_id: str | None = None
    path: str | None = None


@router.get("/health")
async def health():
    return {"ok": True, "ffmpeg": resolver.ffmpeg_exe(), "version": "1.0"}


@router.get("/formats")
async def get_formats():
    return {
        "formats": formats.FORMATS,
        "copy_pairs": {k: sorted(v) for k, v in formats.COPY_PAIRS.items()},
        "lossless_codecs": sorted(formats.LOSSLESS_CODECS),
    }


@router.post("/probe")
async def probe(body: ProbeIn):
    url = (body.url or "").strip().strip('"').strip("'")
    if not url:
        raise HTTPException(400, "请先粘贴视频链接")
    try:
        cfg = store.load_config()
        return await asyncio.to_thread(resolver.probe, url,
                                       cfg.get("cookies_browser", ""), cfg.get("cookies_file", ""))
    except Exception as exc:
        raise HTTPException(400, classify(str(exc)))


@router.post("/tasks")
async def create_task(body: TaskIn):
    if body.url:
        body.url = body.url.strip()
    if not body.url:
        raise HTTPException(400, "链接为空")
    if body.format not in {f["id"] for f in formats.FORMATS}:
        raise HTTPException(400, "不支持的输出格式")
    task = manager.create(body.url, body.format, body.format_id, body.meta)
    return task


@router.post("/tasks/batch")
async def create_batch(body: BatchIn):
    created = []
    for url in [u.strip() for u in body.urls if u and u.strip()]:
        created.append(manager.create(url, body.format))
    if not created:
        raise HTTPException(400, "没有有效链接")
    return {"tasks": created, "count": len(created)}


@router.get("/tasks")
async def list_tasks():
    return {"tasks": manager.snapshot()}


@router.post("/tasks/{tid}/cancel")
async def cancel_task(tid: str):
    task = manager.get(tid)
    if not task:
        raise HTTPException(404, "任务不存在")
    task["canceled"] = True
    if task["status"] in ("queued", "done", "error", "canceled"):
        task["status"] = "canceled"
    return {"ok": True}


@router.delete("/tasks/{tid}")
async def remove_task(tid: str):
    task = manager.get(tid)
    if task:
        task["canceled"] = True
        manager.tasks.pop(tid, None)
    return {"ok": True}


@router.get("/file/{tid}")
async def get_file(tid: str, download: int = 0):
    task = manager.get(tid)
    if not task:
        raise HTTPException(404, "任务不存在")
    path = task.get("output_path")
    if not path or not os.path.exists(path):
        raise HTTPException(404, "文件尚未生成")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=os.path.basename(path),
        content_disposition_type="attachment" if download else "inline",
    )


@router.get("/history")
async def history(limit: int = 30):
    return {"history": store.list_history(limit)}


@router.delete("/history")
async def clear_history():
    store.clear_history()
    return {"ok": True}


@router.get("/settings")
async def get_settings():
    cfg = store.load_config()
    return {
        "output_dir": cfg["output_dir"],
        "cookies_browser": cfg.get("cookies_browser", ""),
        "cookies_file": cfg.get("cookies_file", ""),
        "browser_bridge": cfg.get("browser_bridge", True),
        "browser_exe": cfg.get("browser_exe", ""),
        "concurrency": cfg.get("concurrency", 2),
        "keep_source": cfg.get("keep_source", False),
        "ffmpeg": resolver.ffmpeg_exe(),
        "ytdlp": _ytdlp_version(),
        "default_output": store.DEFAULT_CONFIG["output_dir"],
    }


@router.post("/settings")
async def save_settings(body: SettingsIn):
    patch = body.model_dump(exclude_none=True)
    cfg = store.save_config(patch)
    if "concurrency" in patch:
        manager.sem = asyncio.Semaphore(max(1, int(cfg["concurrency"])))
    manager.config = cfg
    return {"ok": True, **cfg}


@router.post("/open")
async def open_path(body: OpenIn):
    cfg = store.load_config()
    if body.task_id:
        task = manager.get(body.task_id)
        if not task or not task.get("output_path"):
            raise HTTPException(404, "文件不存在")
        path = task["output_path"]
        if not os.path.exists(path):
            raise HTTPException(404, "文件已被移动或删除")
        if sys.platform == "win32":
            subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
        return {"ok": True, "path": path}
    path = body.path or cfg["output_dir"]
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
    return {"ok": True, "path": path}


@router.post("/pick-cookie-file")
async def pick_cookie_file():
    """弹出系统文件选择框，选 cookies.txt。"""
    def pick():
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askopenfilename(
                title="选择 cookies.txt（Netscape 格式）",
                filetypes=[("Cookie 文本", "*.txt"), ("所有文件", "*.*")],
            )
        finally:
            root.destroy()
        return path or ""

    try:
        path = await asyncio.to_thread(pick)
    except Exception as exc:
        raise HTTPException(400, f"无法打开文件选择框：{exc}")
    if path:
        store.save_config({"cookies_file": path})
    return {"ok": bool(path), "path": path}


@router.post("/update-ytdlp")
async def update_ytdlp():
    before = _ytdlp_version()

    def run():
        return subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-U", "yt-dlp"],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )

    proc = await asyncio.to_thread(run)
    after = _ytdlp_version()
    if proc.returncode != 0:
        return {"ok": False, "before": before, "after": after,
                "message": classify(proc.stderr or "升级失败")}
    return {"ok": True, "before": before, "after": after,
            "message": "已是最新版本" if before == after else f"{before} → {after}"}


def _ytdlp_version() -> str:
    try:
        import yt_dlp
        return yt_dlp.version.__version__
    except Exception:
        return "未安装"
