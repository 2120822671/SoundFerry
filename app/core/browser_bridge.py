"""抖音浏览器桥接：借本机 Chromium 系浏览器（联想/Chrome/Edge）拿到真实音轨地址。

抖音的详情接口要求请求签名，纯 HTTP 拿不到；但浏览器里视频能正常播放，
播放时发出的媒体请求地址就在 performance 资源列表里，可直接下载。
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import websocket

PORT = 9222
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")

KNOWN_EXES = [
    r"C:\Program Files (x86)\Lenovo\SLBrowser\SLBrowser.exe",
    r"C:\Program Files\Lenovo\SLBrowser\SLBrowser.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_exe(preferred: str = "") -> str:
    if preferred and os.path.exists(preferred):
        return preferred
    for p in KNOWN_EXES:
        if os.path.exists(p):
            return p
    return ""


def _port_open(port: int = PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _http(path: str, method: str = "GET", timeout: float = 8):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "ignore")
    return json.loads(body) if body.strip().startswith(("[", "{")) else body


def ensure_browser(url: str, exe: str) -> dict:
    """确保有一个带调试端口的浏览器，并把目标页打开。"""
    if _port_open():
        try:
            _http("/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
        except Exception:
            pass
        return {"launched": False, "exe": ""}
    if not exe:
        exe = find_exe()
    if not exe:
        raise RuntimeError("没找到可用的浏览器，请先在设置里填写浏览器 exe 路径")
    subprocess.Popen([exe, f"--remote-debugging-port={PORT}", url],
                     creationflags=0x08000000 if sys.platform == "win32" else 0)
    for _ in range(30):
        time.sleep(0.6)
        if _port_open():
            return {"launched": True, "exe": exe}
    raise RuntimeError("浏览器启动后调试端口未就绪，可能是浏览器已在运行（需完全退出后重试）")


def _pick_target(hint: str = ""):
    pages = [t for t in _http("/json/list")
             if t.get("type") == "page" and "douyin" in (t.get("url") or "")]
    if not pages:
        return None
    vid = ""
    m = re.search(r"/video/(\d+)", hint or "")
    if m:
        vid = m.group(1)
    if vid:
        for t in pages:
            if vid in (t.get("url") or ""):
                return t
    return pages[0]


def _connect(ws_url: str, timeout: float = 20):
    last = None
    for _ in range(3):
        try:
            return websocket.create_connection(ws_url, timeout=timeout, suppress_origin=True)
        except Exception as exc:
            last = exc
            time.sleep(1.5)
    raise RuntimeError(f"连接浏览器调试通道失败：{last}")


def _call(ws, mid: int, method: str, params: dict = None, timeout: float = 25):
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid:
            return msg
    raise RuntimeError("浏览器响应超时")


PROBE_JS = r"""(()=>{
  const v=document.querySelector('video');
  if(v){ if(!v.muted){v.muted=true;} v.play().catch(()=>{}); }
  const urls=[];
  for(const e of performance.getEntriesByType('resource')){
    const n=e.name;
    if(/douyinvod|media-audio|media-video/i.test(n)) urls.push({u:n,s:e.transferSize||0});
  }
  return JSON.stringify({
    title: document.title||'',
    ready: !!v,
    duration: v? (v.duration||0):0,
    urls: urls
  });
})()"""


def resolve(url: str, exe: str = "", wait: int = 25) -> dict:
    info = ensure_browser(url, exe)
    target = None
    deadline = time.time() + wait
    while time.time() < deadline:
        target = _pick_target(url)
        if target:
            break
        time.sleep(1)
    if not target:
        raise RuntimeError("浏览器里没有打开抖音页面")

    ws = _connect(target["webSocketDebuggerUrl"])
    best = None
    audio = None
    title = ""
    duration = 0
    try:
        _call(ws, 1, "Runtime.enable")
        # 轮询到拿到音轨地址为止
        for step in range(30):
            res = _call(ws, 100 + step, "Runtime.evaluate",
                        {"expression": PROBE_JS, "returnByValue": True})
            val = res.get("result", {}).get("result", {}).get("value")
            if not val:
                time.sleep(1)
                continue
            data = json.loads(val)
            title = data.get("title") or title
            duration = data.get("duration") or duration
            urls = [x["u"] for x in data.get("urls", []) if x.get("u")]
            audio = next((u for u in urls if "media-audio" in u), None)
            best = next((u for u in urls if "media-video" in u), None)
            if audio or best:
                break
            time.sleep(1)
    finally:
        try:
            ws.close()
        except Exception:
            pass

    if not audio and not best:
        raise RuntimeError("没能从浏览器里拿到音轨地址（视频可能未开始播放或需要登录）")

    abr = 0
    m = re.search(r"[?&]br=(\d+)", audio or best or "")
    if m:
        abr = int(m.group(1))

    return {
        "url": audio or best,
        "is_audio": bool(audio),
        "title": (title or "").replace(" - 抖音", "").strip(),
        "duration": int(duration or 0),
        "abr": abr,
        "referer": "https://www.douyin.com/",
        "browser": exe or find_exe(),
        "launched": info.get("launched"),
    }
