"""链接解析：先用 yt-dlp 拿元信息与音轨列表，本地文件用 ffmpeg 探测。"""
import json
import os
import re
import subprocess
import sys
import urllib.request

import yt_dlp

from . import formats


def ffmpeg_exe() -> str:
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    local = os.path.join(here, "bin", "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if os.path.exists(local):
        return local
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 未配置时自动查找：工具目录下的 cookies.txt / data/cookies.txt
AUTO_COOKIE_PATHS = (os.path.join(ROOT_DIR, "cookies.txt"),
                     os.path.join(ROOT_DIR, "data", "cookies.txt"))


def auto_cookie_file() -> str:
    for p in AUTO_COOKIE_PATHS:
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return p
    return ""


def _opts(cookies_browser: str = "", cookies_file: str = "") -> dict:
    cookies_file = cookies_file or auto_cookie_file()
    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "skip_download": True, "noplaylist": True,
        "socket_timeout": 25, "retries": 4,
        "extractor_retries": 3, "cachedir": False,
    }
    if cookies_file and os.path.exists(cookies_file):
        opts["cookiefile"] = cookies_file
    elif cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
    return opts


def _parse_audio_tracks(info: dict) -> list:
    raw = info.get("formats") or []
    seen, tracks = set(), []
    for f in raw:
        acodec = f.get("acodec") or "none"
        if acodec == "none":
            continue
        codec = formats.normalize_codec(acodec)
        abr = round(f.get("abr") or 0)
        asr = f.get("asr") or 0
        key = (codec, abr, asr)
        if key in seen:
            continue
        seen.add(key)
        tracks.append({
            "format_id": f.get("format_id"),
            "codec": codec,
            "acodec_raw": acodec,
            "abr": abr,
            "asr": asr,
            "channels": f.get("audio_channels") or 0,
            "ext": f.get("ext"),
            "filesize": f.get("filesize") or f.get("filesize_approx") or 0,
            "language": f.get("language") or "",
            "note": f.get("format_note") or "",
            "vcodec": f.get("vcodec") or "none",
        })
    # 音轨优先（纯音频在前），码率从高到低
    tracks.sort(key=lambda t: (t["vcodec"] != "none", -t["abr"]))
    for i, t in enumerate(tracks):
        t["index"] = i
    return tracks


URL_RE = re.compile(r"https?://[^\s，。、；：！？\"'<>（）()【】\[\]\u4e00-\u9fff]+")
BARE_RE = re.compile(r"(?:v\.douyin\.com|(?:www\.)?douyin\.com|(?:www\.)?iesdouyin\.com)/[\w\-./?=&%]+", re.I)
DOUYIN_ID_RE = re.compile(r"(?:video|note|share/video)/(\d{8,})")


def extract_url(text: str) -> str:
    """从任意粘贴文本（分享口令、带标题的长文本）里抠出可用的链接。"""
    raw = (text or "").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("请先粘贴视频链接")

    m = URL_RE.search(raw)
    if m:
        return _normalize(m.group(0).rstrip(".,;:!?)]}"))

    m = BARE_RE.search(raw)
    if m:
        return _normalize("https://" + m.group(0).rstrip(".,;:!?)]}"))

    if "douyin" in raw.lower() or re.search(r"\d+\.\d+\s+[A-Za-z0-9:/@.]+", raw):
        raise ValueError(
            "这是抖音分享口令，里面没有链接。"
            "请在抖音里点【分享 → 复制链接】，会得到 https://v.douyin.com/xxx/ 这样的地址；"
            "或者在电脑浏览器打开 www.douyin.com 复制视频页地址"
        )
    raise ValueError("这段文字里没有链接。请粘贴以 http/https 开头的视频地址")


def _normalize(url: str) -> str:
    """抖音短链 / iesdouyin 分享页 → 统一成可解析的视频页地址。"""
    low = url.lower()
    if "v.douyin.com" in low:
        return _resolve_short(url)
    m = DOUYIN_ID_RE.search(url)
    if ("iesdouyin.com" in low or "douyin.com" in low) and m:
        return f"https://www.douyin.com/video/{m.group(1)}"
    return url


def _resolve_short(url: str) -> str:
    """跟随 v.douyin.com 短链跳转，取出视频 id。"""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                          "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            "Referer": "https://www.douyin.com/",
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            final = resp.geturl() or ""
        m = DOUYIN_ID_RE.search(final)
        if m:
            return f"https://www.douyin.com/video/{m.group(1)}"
        m = re.search(r"modal_id=(\d{8,})", final)
        if m:
            return f"https://www.douyin.com/video/{m.group(1)}"
    except Exception:
        pass
    return url


def probe(url: str, cookies_browser: str = "", cookies_file: str = "") -> dict:
    """解析链接，返回给前端展示的元信息。url 也可以是本地文件路径。"""
    if os.path.exists(url):
        return _probe_local(url)

    url = extract_url(url)

    try:
        with yt_dlp.YoutubeDL(_opts(cookies_browser, cookies_file)) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        if _is_douyin(url) and re.search(r"cookie", str(exc), re.IGNORECASE):
            return _probe_via_bridge(url)
        raise

    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        if not entries:
            raise ValueError("这个链接里没有可解析的视频")
        info = entries[0]

    tracks = _parse_audio_tracks(info)
    if not tracks:
        # 通用提取器对直链常拿不到音轨信息，用 ffmpeg 直接探测源地址兜底
        candidate = info.get("url") or url
        if candidate.startswith("http"):
            actual = probe_file(candidate)
            if actual.get("codec", "unknown") != "unknown":
                tracks = [{
                    "index": 0, "format_id": None, "codec": actual["codec"],
                    "acodec_raw": actual["codec"], "abr": actual.get("bitrate", 0),
                    "asr": actual.get("sample_rate", 0), "channels": actual.get("channels", 0),
                    "ext": info.get("ext") or actual.get("container", ""),
                    "filesize": info.get("filesize") or 0, "language": "",
                    "note": "直链音轨", "vcodec": "none",
                }]
    if not tracks:
        raise ValueError("该视频没有音轨（无声视频），无音频可提取")

    best = tracks[0]
    codec = best["codec"]
    return {
        "ok": True,
        "is_local": False,
        "title": info.get("title") or "未命名视频",
        "duration": round(info.get("duration") or 0),
        "thumbnail": info.get("thumbnail") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "webpage_url": info.get("webpage_url") or url,
        "ext": info.get("ext") or "",
        "tracks": tracks,
        "source_codec": codec,
        "recommend": formats.recommend(codec),
        "lossless_hint": f"源音轨 {codec.upper()}"
                         + (f" · {best['abr']}kbps" if best.get("abr") else "")
                         + (f" · {best['asr']}Hz" if best.get("asr") else ""),
    }


def _probe_local(path: str) -> dict:
    probe_res = probe_file(path)
    codec = probe_res.get("codec", "unknown")
    return {
        "ok": True,
        "is_local": True,
        "title": os.path.splitext(os.path.basename(path))[0],
        "duration": probe_res.get("duration", 0),
        "thumbnail": "",
        "uploader": "本地文件",
        "webpage_url": path,
        "ext": os.path.splitext(path)[1].lstrip("."),
        "tracks": [{
            "index": 0, "format_id": None, "codec": codec, "acodec_raw": codec,
            "abr": probe_res.get("bitrate", 0), "asr": probe_res.get("sample_rate", 0),
            "channels": probe_res.get("channels", 0), "ext": probe_res.get("container", ""),
            "filesize": os.path.getsize(path), "language": "", "note": "本地音轨", "vcodec": "none",
        }],
        "source_codec": codec,
        "recommend": formats.recommend(codec),
        "lossless_hint": f"源音轨 {codec.upper()}",
    }


def _is_douyin(url: str) -> bool:
    return "douyin.com" in (url or "").lower()


def _probe_via_bridge(url: str) -> dict:
    """抖音兜底：借本机浏览器拿到真实音轨地址。"""
    from .. import store
    from . import browser_bridge

    cfg = store.load_config()
    if not cfg.get("browser_bridge", True):
        raise ValueError("抖音需要 Cookie 或开启「浏览器桥接」，请在设置里打开")

    result = browser_bridge.resolve(url, cfg.get("browser_exe", ""))
    codec = "aac"
    track = {
        "index": 0, "format_id": "browser-bridge", "codec": codec,
        "acodec_raw": "mp4a", "abr": result.get("abr") or 0, "asr": 0,
        "channels": 2, "ext": "m4a", "filesize": 0, "language": "",
        "note": "浏览器桥接音轨", "vcodec": "none",
    }
    return {
        "ok": True,
        "is_local": False,
        "title": result.get("title") or "抖音视频",
        "duration": result.get("duration") or 0,
        "thumbnail": "",
        "uploader": "",
        "webpage_url": url,
        "ext": "m4a",
        "tracks": [track],
        "source_codec": codec,
        "recommend": "m4a",
        "lossless_hint": f"浏览器桥接 · 源音轨 {codec.upper()}"
                         + (f" · {track['abr']}kbps" if track["abr"] else ""),
        "direct_url": result["url"],
        "referer": result.get("referer", "https://www.douyin.com/"),
        "bridge": True,
    }


_AUDIO_RE = re.compile(r"Audio:\s*(\w+)[^,]*,\s*(\d+)\s*Hz,\s*(\w+)", re.IGNORECASE)
_BR_RE = re.compile(r"(\d+)\s*kb/s", re.IGNORECASE)
_DUR_RE = re.compile(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)")


def probe_file(path: str, timeout: int = 45) -> dict:
    """用 ffmpeg -i 的 stderr 解析音轨参数（不依赖 ffprobe）。path 可以是本地文件或 http(s) 地址。"""
    args = [ffmpeg_exe(), "-hide_banner"]
    if path.startswith("http"):
        args += ["-rw_timeout", "30000000"]
    args += ["-i", path]
    try:
        proc = subprocess.run(
            args,
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            timeout=timeout,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )
        stderr = proc.stderr or ""
    except (subprocess.TimeoutExpired, OSError):
        stderr = ""
    result = {"codec": "unknown", "sample_rate": 0, "channels": 0, "bitrate": 0,
              "duration": 0, "container": ""}
    m = _AUDIO_RE.search(stderr)
    if m:
        result["codec"] = formats.normalize_codec(m.group(1))
        result["sample_rate"] = int(m.group(2))
        result["channels"] = 2 if m.group(3).lower() in ("stereo", "2.0") else 1
    br = _BR_RE.search(stderr)
    if br:
        result["bitrate"] = int(br.group(1))
    dur = _DUR_RE.search(stderr)
    if dur:
        h, mi, se = dur.groups()
        result["duration"] = round(int(h) * 3600 + int(mi) * 60 + float(se))
    cont = re.search(r"Input #0,\s*([\w,]+)", stderr)
    if cont:
        result["container"] = cont.group(1).split(",")[0]
    return result
