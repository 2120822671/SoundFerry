"""错误分类：把 yt-dlp / ffmpeg 的原始报错翻译成用户能看懂的一行话。"""
import re

RULES = [
    (r"(Fresh cookies|not necessarily logged in|cookies are needed)",
     "抖音要求带上 Cookie：请在设置里选择浏览器导出的 cookies.txt（详见设置页说明），"
     "导出前先用浏览器打开一次 douyin.com 并让视频正常加载"),
    (r"(unsupported url|no suitable|no video formats|is not a valid URL)",
     "链接无法识别：该站点或该链接不受支持，试试视频页面的原始链接"),
    (r"(private video|login required|sign in|members-only|需要登录|premium)",
     "该视频需要登录或会员权限，请在设置里导入你浏览器的 Cookie 后重试"),
    (r"(video unavailable|removed|deleted|not available in your country|404)",
     "视频不可用：可能已删除、地区限制或链接已失效"),
    (r"(drm|protected|encrypted)", "该内容受版权保护（DRM），无法提取"),
    (r"(no audio|does not contain audio|没有音轨)", "这个视频没有音轨，无音频可提取"),
    (r"(timed out|timeout|Connection|Temporary failure|getaddrinfo|SSL|proxy)",
     "网络异常：连接失败或超时，检查网络或代理后重试"),
    (r"(HTTP Error 403|Forbidden)", "服务器拒绝访问（403），可能需要在设置里导入 Cookie"),
    (r"(HTTP Error 429|Too Many Requests)", "请求过于频繁（429），稍等一会儿再试"),
    (r"(disk|No space left|ENOSPC)", "磁盘空间不足，清理输出目录后重试"),
    (r"(Permission denied|WinError 5|Access is denied)", "文件被占用或无权限写入，换个输出目录试试"),
    (r"(Invalid data|moov atom not found|could not find codec)", "文件损坏或不完整，重新下载试试"),
]


FRIENDLY_PREFIX = ("这段文字里没有", "这是抖音分享口令", "该视频没有音轨", "这个链接里没有",
                   "请先粘贴视频链接", "不支持的输出格式", "视频不可用")


def classify(msg: str) -> str:
    text = (msg or "").strip()
    # 自己抛出的中文提示原样返回，不要再套一层"处理失败"
    if any(text.startswith(p) for p in FRIENDLY_PREFIX):
        return text
    for pattern, friendly in RULES:
        if re.search(pattern, text, re.IGNORECASE):
            return friendly
    # 兜底：截断原始报错，去掉冗长的 traceback 前缀
    clean = re.sub(r"\x1b\[[0-9;]*m", "", text).strip()
    clean = clean.split("\n")[-1][:160]
    return f"处理失败：{clean}" if clean else "处理失败，请重试"
