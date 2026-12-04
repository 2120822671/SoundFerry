"""下载器：yt-dlp 只取音轨（不拖整个视频），带速度/ETA 回调。"""
import os

import yt_dlp


def download(url: str, work_dir: str, on_progress, format_id=None, cookies_browser: str = "",
             on_log=None, cookies_file: str = ""):
    """下载音轨到 work_dir，返回 (文件绝对路径, info)。"""
    os.makedirs(work_dir, exist_ok=True)
    outtmpl = os.path.join(work_dir, "source.%(ext)s")

    def hook(d):
        try:
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                pct = (done / total * 100) if total else 0
                on_progress({
                    "percent": round(min(pct, 99.0), 1),
                    "downloaded": done,
                    "total": total,
                    "speed": d.get("speed") or 0,
                    "eta": d.get("eta") or 0,
                    "fragment": d.get("fragment_index") or 0,
                })
            elif d.get("status") == "finished":
                on_progress({"percent": 99.0, "speed": 0, "eta": 0})
        except Exception:
            pass

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "outtmpl": outtmpl,
        "progress_hooks": [hook],
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 5,
        "overwrites": True,
        "nopart": False,
        "logger": _Logger(on_log) if on_log else None,
    }
    if format_id:
        # 用户指定的音轨优先；拿不到时退回最佳音轨
        opts["format"] = f"{format_id}/bestaudio/best"
    else:
        opts["format"] = "bestaudio/best"
    if cookies_file:
        opts["cookiefile"] = cookies_file
    elif cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
    else:
        from .resolver import auto_cookie_file
        auto = auto_cookie_file()
        if auto:
            opts["cookiefile"] = auto

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            info = entries[0] if entries else info

    path = None
    for rd in (info.get("requested_downloads") or []):
        if rd.get("filepath") and os.path.exists(rd["filepath"]):
            path = rd["filepath"]
            break
    if not path:
        candidate = ydl.prepare_filename(info)
        if os.path.exists(candidate):
            path = candidate

    if not path or not os.path.exists(path):
        # 兜底：扫工作目录
        for f in sorted(os.listdir(work_dir), key=lambda x: os.path.getsize(os.path.join(work_dir, x)), reverse=True):
            p = os.path.join(work_dir, f)
            if os.path.isfile(p) and not f.endswith((".part", ".ytdl")):
                path = p
                break
    if not path:
        raise RuntimeError("下载完成但找不到音频文件")
    return path, info


class _Logger:
    def __init__(self, cb):
        self.cb = cb

    def debug(self, msg):
        if self.cb and msg and not msg.startswith("["):
            self.cb(msg)

    def info(self, msg):
        pass

    def warning(self, msg):
        if self.cb:
            self.cb(msg)

    def error(self, msg):
        if self.cb:
            self.cb(msg)


def download_direct(url: str, work_dir: str, on_progress, referer: str = "",
                    duration: float = 0, ua: str = "") -> str:
    """直接下载媒体地址（抖音音轨等），走 ffmpeg，带 Referer 头与进度。"""
    import re
    import subprocess
    import sys

    from .resolver import ffmpeg_exe

    os.makedirs(work_dir, exist_ok=True)
    out = os.path.join(work_dir, "source.m4a")
    if not ua:
        ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
    headers = f"Referer: {referer}\r\nUser-Agent: {ua}\r\n"
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-headers", headers,
           "-i", url, "-map", "0:a:0", "-c:a", "copy",
           "-progress", "pipe:1", "-nostats", out]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="ignore",
                            creationflags=0x08000000 if sys.platform == "win32" else 0)
    for line in proc.stdout:
        m = re.match(r"out_time_us=(\d+)", line.strip())
        if m and duration:
            pct = min(int(m.group(1)) / (duration * 1_000_000) * 100, 99)
            on_progress({"percent": round(pct, 1), "speed": 0, "eta": 0})
    proc.stdout.close()
    err = proc.stderr.read()
    proc.stderr.close()
    if proc.wait() != 0 or not os.path.exists(out):
        raise RuntimeError(f"下载音轨失败：{(err or '')[-300:]}")
    return out
