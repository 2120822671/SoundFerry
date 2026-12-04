"""任务调度：解析 → 下载 → 提取 → 无损校验，全程进度回写。"""
import asyncio
import os
import re
import shutil
import time
import urllib.request
import uuid

from . import store
from .core import downloader, extractor, formats, resolver
from .core.errors import classify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "cache")
BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def sanitize(name: str, limit: int = 90) -> str:
    name = BAD_CHARS.sub(" ", name or "").strip()
    name = re.sub(r"\s+", " ", name)
    name = name.strip(" .")
    if not name:
        name = "音频"
    return name[:limit].rstrip(" .")


def unique_path(directory: str, base: str, ext: str) -> str:
    path = os.path.join(directory, f"{base}.{ext}")
    if not os.path.exists(path):
        return path
    i = 2
    while True:
        candidate = os.path.join(directory, f"{base} ({i}).{ext}")
        if not os.path.exists(candidate):
            return candidate
        i += 1


class TaskManager:
    def __init__(self):
        self.tasks = {}
        self.config = store.load_config()
        self.sem = asyncio.Semaphore(max(1, int(self.config.get("concurrency", 2))))

    # ---------- 任务创建 ----------
    def create(self, url: str, target_format: str = None, format_id=None, meta: dict = None) -> dict:
        tid = uuid.uuid4().hex[:12]
        task = {
            "id": tid,
            "url": url.strip(),
            "title": (meta or {}).get("title") or "解析中…",
            "thumbnail": (meta or {}).get("thumbnail") or "",
            "duration": (meta or {}).get("duration") or 0,
            "uploader": (meta or {}).get("uploader") or "",
            "source_codec": (meta or {}).get("source_codec") or "",
            "format": target_format or (meta or {}).get("recommend") or "m4a",
            "format_id": format_id,
            "status": "queued",
            "stage": "排队中",
            "percent": 0,
            "download_percent": 0,
            "speed": 0,
            "eta": 0,
            "plan_mode": "",
            "lossless": None,
            "verified": None,
            "verify_text": "",
            "warning": "",
            "error": "",
            "output_path": "",
            "filename": "",
            "size": 0,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "started_at": 0,
            "finished_at": 0,
            "canceled": False,
        }
        self.tasks[tid] = task
        asyncio.create_task(self._run(task, meta or {}))
        return task

    def _patch(self, task, **kw):
        for k, v in kw.items():
            task[k] = v

    # ---------- 主流程 ----------
    async def _run(self, task: dict, pre_meta: dict):
        async with self.sem:
            if task["canceled"]:
                self._patch(task, status="canceled", stage="已取消")
                return
            task["started_at"] = time.time()
            work_dir = os.path.join(CACHE_DIR, task["id"])
            out_path = ""
            try:
                self._patch(task, status="parsing", stage="解析视频…", percent=2)
                meta = pre_meta if pre_meta.get("tracks") else await asyncio.to_thread(
                    resolver.probe, task["url"], self.config.get("cookies_browser", ""),
                    self.config.get("cookies_file", ""))

                track = None
                if task.get("format_id"):
                    track = next((t for t in meta["tracks"] if t["format_id"] == task["format_id"]), None)
                if not track:
                    track = meta["tracks"][0]

                self._patch(
                    task,
                    title=meta["title"],
                    thumbnail=meta.get("thumbnail") or "",
                    duration=meta.get("duration") or 0,
                    uploader=meta.get("uploader") or "",
                    source_codec=track["codec"],
                )

                plan = formats.make_plan(track["codec"], task["format"],
                                         track.get("abr"), track.get("asr"))
                self._patch(task, plan_mode=plan["mode"], lossless=plan["lossless"], warning=plan["warning"])

                if task["canceled"]:
                    raise asyncio.CancelledError()

                # ---- 下载 ----
                self._patch(task, status="downloading", stage="下载音轨…", percent=4)

                def on_dl(p):
                    if task["canceled"]:
                        raise RuntimeError("__canceled__")
                    dp = p.get("percent", 0)
                    task["download_percent"] = dp
                    task["percent"] = round(4 + dp * 0.81, 1)
                    task["speed"] = p.get("speed") or 0
                    task["eta"] = p.get("eta") or 0
                    frag = p.get("fragment") or 0
                    task["stage"] = "下载音轨…" if not frag else f"下载音轨… ({frag} 片)"

                if meta.get("direct_url"):
                    src_path = await asyncio.to_thread(
                        downloader.download_direct, meta["direct_url"], work_dir, on_dl,
                        meta.get("referer", ""), meta.get("duration") or 0)
                    info = {}
                else:
                    src_path, info = await asyncio.to_thread(
                        downloader.download, task["url"], work_dir, on_dl,
                        track.get("format_id"), self.config.get("cookies_browser", ""), None,
                        self.config.get("cookies_file", ""))

                if task["canceled"]:
                    raise asyncio.CancelledError()

                # 下载到的东西可能是完整视频：以实际文件的音轨参数为准
                actual = await asyncio.to_thread(resolver.probe_file, src_path)
                if actual.get("codec") and actual["codec"] != "unknown":
                    plan = formats.make_plan(actual["codec"], task["format"],
                                             actual.get("bitrate"), actual.get("sample_rate"))
                    self._patch(task, source_codec=actual["codec"], plan_mode=plan["mode"],
                                lossless=plan["lossless"], warning=plan["warning"])
                if actual.get("duration"):
                    self._patch(task, duration=actual["duration"])

                # ---- 提取 ----
                self._patch(task, status="extracting", stage="提取音频…", percent=86)
                cfg = store.load_config()
                # 标题里常带 #话题# 尾巴，去掉后再做文件名
                clean_title = re.sub(r"[#＃].*$", "", task["title"]).strip() or task["title"]
                base = sanitize(clean_title)
                out_path = unique_path(cfg["output_dir"], base, plan["ext"])

                cover_path = None
                thumb = task.get("thumbnail")
                if thumb:
                    cover_path = await asyncio.to_thread(self._fetch_cover, thumb, work_dir)

                def on_ex(pct):
                    task["percent"] = round(86 + pct * 0.13, 1)
                    task["stage"] = f"提取音频… {int(pct)}%"

                result = await asyncio.to_thread(
                    extractor.extract, src_path, out_path, plan, cover_path,
                    actual.get("duration") or task.get("duration") or 0,
                    actual.get("sample_rate") or 0, on_ex)

                if not result.get("ok"):
                    if task["canceled"]:
                        raise asyncio.CancelledError()
                    # 提取失败但下载成功时，直接把源文件当成品交付，避免白跑一趟
                    raise RuntimeError(result.get("error") or "ffmpeg 提取失败")

                self._patch(task, status="verifying", stage="无损校验…", percent=99)
                verify = await asyncio.to_thread(extractor.verify, src_path, out_path, plan["mode"])

                self._patch(
                    task, status="done", stage="已完成", percent=100,
                    output_path=out_path, filename=os.path.basename(out_path),
                    size=result.get("size") or 0, verified=verify.get("verified"),
                    verify_text=verify.get("text", ""), finished_at=time.time(),
                )
                store.add_history(task)

            except asyncio.CancelledError:
                self._patch(task, status="canceled", stage="已取消", finished_at=time.time())
            except Exception as exc:
                if task["canceled"] or "__canceled__" in str(exc):
                    self._patch(task, status="canceled", stage="已取消", finished_at=time.time())
                else:
                    msg = classify(str(exc))
                    self._patch(task, status="error", stage="失败", error=msg,
                                finished_at=time.time(), percent=task.get("percent", 0))
                    store.add_history(task)
            finally:
                if not self.config.get("keep_source"):
                    shutil.rmtree(work_dir, ignore_errors=True)

    def _fetch_cover(self, url: str, work_dir: str):
        try:
            os.makedirs(work_dir, exist_ok=True)
            path = os.path.join(work_dir, "cover.jpg")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp, open(path, "wb") as f:
                f.write(resp.read())
            return path if os.path.getsize(path) > 1024 else None
        except Exception:
            return None

    # ---------- 查询 ----------
    def snapshot(self) -> list:
        return sorted(self.tasks.values(), key=lambda t: t["started_at"] or 9e9)

    def get(self, tid: str):
        return self.tasks.get(tid)
