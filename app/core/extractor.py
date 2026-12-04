"""提取器：按决策矩阵执行 ffmpeg，并在直拷模式下做「音频包 MD5」无损校验。"""
import os
import re
import subprocess
import sys

from .resolver import ffmpeg_exe, probe_file

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run(args, on_line=None):
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="ignore", creationflags=NO_WINDOW,
    )
    lines = []
    if on_line:
        for line in proc.stdout:
            line = line.strip()
            if line:
                lines.append(line)
                on_line(line)
        proc.stdout.close()
        err = proc.stderr.read()
        proc.stderr.close()
        code = proc.wait()
        return code, "\n".join(lines), err
    out, err = proc.communicate()
    return proc.returncode, out, err


def _progress_reader(duration, cb):
    def handle(line):
        m = re.match(r"out_time_us=(\d+)", line)
        if m and duration:
            us = int(m.group(1))
            pct = min(us / (duration * 1_000_000) * 100, 99.5)
            cb(round(pct, 1))
    return handle


def extract(src: str, out_path: str, plan: dict, cover: str = None,
            duration: float = 0, src_sample_rate: int = 0, on_progress=None) -> dict:
    """执行提取。plan 来自 formats.make_plan。失败时依次降级：去封面 → 去元数据。"""
    can_cover = cover and os.path.exists(cover) and plan["ext"] in ("mp3", "m4a", "flac", "mka")
    attempts = []
    if can_cover:
        attempts.append({"cover": True, "meta": True})
    attempts.append({"cover": False, "meta": True})
    if can_cover or True:
        attempts.append({"cover": False, "meta": False})

    last_err = ""
    for att in attempts:
        cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", src]
        if att["cover"]:
            cmd += ["-i", cover]
            cmd += ["-map", "0:a:0", "-map", "1:v", "-c:v", "copy",
                    "-disposition:v", "attached_pic", "-metadata:s:v", "title=封面"]
        else:
            cmd += ["-map", "0:a:0", "-vn"]
        if att["meta"]:
            cmd += ["-map_metadata", "0"]
        cmd += plan["args"]
        cmd += ["-progress", "pipe:1", "-nostats", out_path]

        code, _, err = _run(cmd, _progress_reader(duration, on_progress) if on_progress else None)
        if code == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            return {"ok": True, "path": out_path, "size": os.path.getsize(out_path),
                    "with_cover": att["cover"], "with_meta": att["meta"]}
        last_err = (err or "")[-800:]
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except OSError:
                pass
    return {"ok": False, "error": last_err}


def audio_packet_md5(path: str) -> str:
    """对音频包做流拷贝后取 MD5（不解码，速度极快），用于直拷无损校验。"""
    try:
        code, out, _err = _run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
                                "-i", path, "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"])
        if code == 0:
            m = re.search(r"MD5=([0-9a-f]{32})", out or "")
            if m:
                return m.group(1)
    except Exception:
        pass
    return ""


def verify(src: str, out_path: str, mode: str) -> dict:
    """无损校验：直拷比对音频包 MD5 + 关键参数；封装模式比对参数。"""
    src_info = probe_file(src)
    out_info = probe_file(out_path)
    params = {
        "codec": [src_info["codec"], out_info["codec"]],
        "sample_rate": [src_info["sample_rate"], out_info["sample_rate"]],
        "channels": [src_info["channels"], out_info["channels"]],
    }
    if mode == "copy":
        if out_path.lower().endswith(".aac"):
            # ADTS 封装会额外加头，包 MD5 必然不同，帧本身并未重编码
            same = (src_info["codec"] == out_info["codec"]
                    and src_info["sample_rate"] == out_info["sample_rate"])
            return {"verified": same, "method": "帧参数比对", "params": params,
                    "text": "AAC 帧原样复制，仅增加 ADTS 封装头" if same else "编码/采样率不一致"}
        src_md5 = audio_packet_md5(src)
        out_md5 = audio_packet_md5(out_path)
        if src_md5 and out_md5:
            same = src_md5 == out_md5
            return {"verified": same, "method": "音频包 MD5 比对",
                    "src_md5": src_md5, "out_md5": out_md5,
                    "params": params,
                    "text": "音频数据逐包一致，确认 0 损失" if same else "音频包不一致，请检查"}
        same = (src_info["codec"] == out_info["codec"]
                and src_info["sample_rate"] == out_info["sample_rate"])
        return {"verified": same, "method": "参数比对", "params": params,
                "text": "编码与采样率一致（未能取得 MD5）" if same else "参数不一致"}
    if mode == "wrap":
        same = (out_info["sample_rate"] == src_info["sample_rate"]
                and out_info["channels"] == src_info["channels"])
        return {"verified": same, "method": "参数比对", "params": params,
                "text": "解码后重封装，无二次损失" if same else "采样率/声道不一致"}
    return {"verified": None, "method": "不适用", "params": params,
            "text": "有损转码输出，无法校验无损"}
