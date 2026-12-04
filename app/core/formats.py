"""格式决策矩阵：给定源音轨编码与目标格式，决定用「直拷 / 无损封装 / 有损转码」哪条路径。"""

FORMATS = [
    {"id": "m4a", "label": "M4A", "ext": "m4a", "desc": "AAC 封装 · 体积小兼容好", "default": True},
    {"id": "mp3", "label": "MP3", "ext": "mp3", "desc": "最通用的有损格式", "default": False},
    {"id": "wav", "label": "WAV", "ext": "wav", "desc": "PCM 未压缩 · 体积大", "default": False},
    {"id": "flac", "label": "FLAC", "ext": "flac", "desc": "无损压缩 · 归档首选", "default": False},
    {"id": "aac", "label": "AAC", "ext": "aac", "desc": "ADTS 裸流", "default": False},
    {"id": "ogg", "label": "OGG", "ext": "ogg", "desc": "Opus / Vorbis 封装", "default": False},
    {"id": "mka", "label": "MKA", "ext": "mka", "desc": "万能无损容器", "default": False},
]

CODEC_ALIAS = {
    "mp4a": "aac", "aac": "aac", "mp3": "mp3", "mp2": "mp3",
    "opus": "opus", "vorbis": "vorbis", "flac": "flac", "alac": "alac",
    "ec-3": "eac3", "eac3": "eac3", "ac-3": "ac3", "ac3": "ac3", "dts": "dts",
    "truehd": "truehd", "wma": "wma", "wmav2": "wma", "pcm_s16le": "pcm",
    "pcm_s24le": "pcm", "pcm_s32le": "pcm", "pcm_f32le": "pcm",
}

# 各编码器的码率上限（超过会直接失败）
BITRATE_CAP = {"aac": 320, "mp3": 320, "opus": 192, "vorbis": 192}

# 无损编码族（用于判断「再次封装是否引入损失」）
LOSSLESS_CODECS = {"flac", "alac", "pcm", "truehd", "wma_lossless"}

COPY_PAIRS = {
    # (目标格式): 可以直接 -c:a copy 的源编码集合
    "m4a": {"aac", "alac"},
    "mp3": {"mp3"},
    "flac": {"flac"},
    "ogg": {"opus", "vorbis"},
    "aac": {"aac"},
    "mka": {"aac", "mp3", "opus", "vorbis", "flac", "alac", "ac3", "eac3", "dts", "truehd", "wma", "pcm"},
}


def normalize_codec(name: str) -> str:
    if not name:
        return "unknown"
    low = name.lower()
    for key, val in CODEC_ALIAS.items():
        if key in low:
            return val
    return low


def make_plan(src_codec: str, target: str, src_bitrate=None, src_sample_rate=None) -> dict:
    """返回 {mode, lossless, args, ext, warning, note}
    mode: copy(音频包零处理) / wrap(解码后无损封装) / encode(有损转码)
    """
    codec = normalize_codec(src_codec)
    fmt = next((f for f in FORMATS if f["id"] == target), None)
    if fmt is None:
        raise ValueError(f"不支持的输出格式: {target}")
    ext = fmt["ext"]
    br = int(src_bitrate or 0) or 192
    sr = int(src_sample_rate or 0)

    # 1) 直拷
    if codec in COPY_PAIRS.get(target, set()):
        args = ["-c:a", "copy"]
        if target == "aac":
            args += ["-f", "adts"]
        note = "音频包原样搬出，未解码、未重编码，0 损失"
        return {"mode": "copy", "lossless": True, "args": args, "ext": ext, "note": note, "warning": ""}

    # 2) 无损封装
    if target == "wav":
        args = ["-c:a", "pcm_s16le"] + (["-ar", str(sr)] if sr else [])
        return {"mode": "wrap", "lossless": True, "args": args, "ext": ext,
                "note": "解码为 PCM，不引入二次损失", "warning": ""}
    if target == "flac":
        args = ["-c:a", "flac"]
        return {"mode": "wrap", "lossless": True, "args": args, "ext": ext,
                "note": "解码后无损压缩，不引入二次损失", "warning": ""}
    if target == "mka":
        args = ["-c:a", "copy"]
        return {"mode": "copy", "lossless": True, "args": args, "ext": ext,
                "note": "Matroska 容器可容纳该编码，原样封装", "warning": ""}

    # 3) 有损转码
    warn = f"源音轨为 {codec.upper()}，输出 {target.upper()} 需要重新编码，会有二次压缩损失"
    if target == "m4a":
        args = ["-c:a", "aac", "-b:a", f"{_clamp(br, 192, 'aac')}k"]
    elif target == "mp3":
        args = ["-c:a", "libmp3lame", "-b:a", f"{_clamp(br, 192, 'mp3')}k"]
    elif target == "ogg":
        args = ["-c:a", "libopus", "-b:a", f"{_clamp(br, 128, 'opus')}k"]
    elif target == "aac":
        args = ["-c:a", "aac", "-b:a", f"{_clamp(br, 192, 'aac')}k", "-f", "adts"]
    else:
        args = ["-c:a", "aac", "-b:a", f"{_clamp(br, 192, 'aac')}k"]
    return {"mode": "encode", "lossless": False, "args": args, "ext": ext,
            "note": "重新编码输出", "warning": warn}


def _clamp(bitrate: int, default: int, codec: str) -> int:
    """码率取源码率与默认值的高者，但不超过编码器上限。"""
    return min(max(int(bitrate or 0), default), BITRATE_CAP.get(codec, 320))


def recommend(src_codec: str) -> str:
    """根据源编码推荐最优（零损失）的输出格式。"""
    codec = normalize_codec(src_codec)
    if codec in ("aac", "alac"):
        return "m4a"
    if codec == "mp3":
        return "mp3"
    if codec == "flac":
        return "flac"
    if codec in ("opus", "vorbis"):
        return "ogg"
    return "flac"


def badge(plan_mode: str) -> str:
    return {"copy": "无损直取", "wrap": "无损封装", "encode": "有损转码"}.get(plan_mode, "未知")
