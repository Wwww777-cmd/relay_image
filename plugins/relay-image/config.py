import ctypes
import json
import os
import re
import tempfile
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlsplit


CONFIG = Path(os.environ["LOCALAPPDATA"]) / "RelayImage" / "settings.dat"
MODES = ("OpenAI Images", "Chat Completions", "Gemini", "自定义 JSON")
DEFAULTS = {
    "endpoint": "", "edit_endpoint": "", "key": "", "model": "", "mode": MODES[0],
    "header": "Authorization", "prefix": "Bearer",
    "template": '{\n  "model": "{model}",\n  "prompt": "{prompt}"\n}',
    "result_path": "", "output": str(Path.home() / "Pictures" / "中转生图"),
}


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect(data, decrypt=False):
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    dest = Blob()
    api = ctypes.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise OSError("Windows 无法读取或保护此用户的设置。")
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def load():
    if not CONFIG.exists():
        return DEFAULTS.copy()
    return {**DEFAULTS, **json.loads(protect(CONFIG.read_bytes(), decrypt=True))}


def save(values):
    url = urlsplit(values["endpoint"])
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise ValueError("请填写有效的 HTTP 或 HTTPS 接口地址。")
    edit_url = urlsplit(values.get("edit_endpoint", ""))
    if values.get("edit_endpoint") and (edit_url.scheme not in ("http", "https") or not edit_url.hostname or edit_url.username or edit_url.password):
        raise ValueError("请填写有效的图片编辑接口地址，或留空使用自动路径。")
    if not values["model"] or values["mode"] not in MODES:
        raise ValueError("请选择接口格式并填写模型名称。")
    if not Path(values["output"]).is_absolute():
        raise ValueError("请为图片选择一个绝对路径。")
    if values["key"] and not re.fullmatch(r"[A-Za-z0-9_-]+", values["header"]):
        raise ValueError("请填写有效的鉴权请求头名称。")
    if any(c in values[field] for field in ("key", "prefix") for c in "\r\n"):
        raise ValueError("密钥和鉴权前缀应为单行。")
    if values["mode"] == MODES[3] and not isinstance(json.loads(values["template"]), dict):
        raise ValueError("请求模板必须是 JSON 对象。")
    data = protect(json.dumps(values, ensure_ascii=False).encode())
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as file:
        tmp = Path(file.name)
        file.write(data)
    try:
        os.replace(tmp, CONFIG)
    finally:
        tmp.unlink(missing_ok=True)
