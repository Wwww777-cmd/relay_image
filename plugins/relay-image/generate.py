import base64
import binascii
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from config import MODES


class RelayError(Exception):
    pass


IMAGE_LIMIT = 50 * 1024 * 1024
EDITABLE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_http(request, *, downloading=False):
    node = os.environ.get("CODEX_MCP_NODE_PATH") or shutil.which("node")
    if node:
        payload = request.data or b""
        headers = dict(request.header_items())
        if not downloading:
            headers.update(request.unredirected_hdrs)
        script = (
            "let s='';for await(const c of process.stdin)s+=c;"
            "const x=JSON.parse(s);"
            "fetch(x.url,{method:x.method,headers:x.headers,body:x.body||undefined,"
            "signal:AbortSignal.timeout(x.timeout)}).then(async r=>{"
            "const b=Buffer.from(await r.arrayBuffer());"
            "if(b.length>41943040)throw Error('RESPONSE_TOO_LARGE');"
            "console.log(JSON.stringify({status:r.status,body:b.toString('base64')}))"
            "}).catch(e=>{console.log(JSON.stringify({error:e.name==='TimeoutError'?'TIMEOUT':"
            "String(e.message).slice(0,120)}))})"
        )
        wire = json.dumps({
            "url": request.full_url,
            "method": request.get_method(),
            "headers": headers,
            "body": base64.b64encode(payload).decode() if payload else "",
            "timeout": 120000 if downloading else 480000,
        })
        if payload:
            script = script.replace("body:x.body||undefined,", "body:x.body?Buffer.from(x.body,'base64'):undefined,")
        try:
            result = subprocess.run(
                [node, "-e", script], input=wire, capture_output=True,
                text=True, encoding="utf-8", timeout=500 if not downloading else 130,
                check=False,
            )
            response = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            raise RelayError("无法连接中转站，请检查网络或稍后再试。") from None
        if response.get("error"):
            if response["error"] == "TIMEOUT":
                raise RelayError("中转站响应超时，请稍后再试。")
            raise RelayError("连接失败，请检查端点、网络和中转站状态。")
        body = base64.b64decode(response.get("body", ""))
        status = response.get("status", 0)
        if status < 200 or status >= 300:
            raise RelayError(upstream_error(status, body))
        return body

    opener = build_opener() if downloading else build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=120 if downloading else 480) as response:
            limit = 40 * 1024 * 1024
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise RelayError("响应超过 40 MiB，请选择较小的图片尺寸。")
            return payload
    except HTTPError as exc:
        action = "下载图片" if downloading else "生图请求"
        hints = {401: "请检查密钥和鉴权方式。", 403: "请检查访问权限。",
                 404: "请检查端点和模型名称。", 429: "请检查额度或稍后再试。",
                 400: "请检查模型名称、接口格式和请求字段。"}
        raise RelayError(f"{action}失败（HTTP {exc.code}）。" + hints.get(exc.code, "")) from None
    except (URLError, OSError, ValueError, UnicodeError):
        raise RelayError("连接失败，请检查端点、网络和中转站状态。") from None


def upstream_error(status, body):
    reason = ""
    try:
        result = json.loads(body)
        error = result.get("error")
        if isinstance(error, dict):
            result = error
        code = result.get("code")
        message = result.get("message")
        if isinstance(code, str) and code:
            reason = code
        if isinstance(message, str) and message:
            reason = f"{reason}: {message}" if reason else message
    except (ValueError, UnicodeError, AttributeError):
        text = body.decode("utf-8", "replace")
        match = re.search(r"error code:\s*(\d{3,4})", text, re.IGNORECASE)
        if match:
            reason = f"Cloudflare {match.group(1)}"
    if status == 401:
        hint = "请在中转生图设置里更新有效的 API Key。"
    elif status == 403:
        hint = "请检查账号权限和中转站访问规则。"
    elif status == 404:
        hint = "请检查端点和模型名称。"
    elif status == 429:
        hint = "请检查额度或稍后再试。"
    elif status >= 500:
        hint = "中转站上游服务暂时异常，请稍后重试。"
    elif status == 400:
        hint = "请检查接口格式、模型名称和请求字段。"
    else:
        hint = ""
    detail = f" 上游返回：{reason[:240]}" if reason else ""
    return f"生图请求失败（HTTP {status}）。{hint}{detail}"


def endpoint(cfg, operation="generate"):
    if operation == "edit" and cfg.get("edit_endpoint"):
        return cfg["edit_endpoint"].replace("{model}", quote(cfg["model"], safe=""))
    mode = cfg["mode"]
    url = urlsplit(cfg["endpoint"].replace("{model}", quote(cfg["model"], safe="")))
    path = url.path.rstrip("/")
    if mode == MODES[0] and operation == "edit":
        if path in ("", "/v1", "/v1/images/generations"):
            path = "/v1/images/edits"
    elif mode in MODES[:2] and path in ("", "/v1"):
        path = "/v1/" + ("images/generations" if mode == MODES[0] else "chat/completions")
    elif mode == MODES[2] and path in ("", "/v1beta", "/v1"):
        path = (path or "/v1beta") + "/models/" + quote(cfg["model"], safe="") + ":generateContent"
    else:
        path = url.path
    return urlunsplit(url._replace(path=path))


def substitute(node, values):
    if isinstance(node, dict):
        return {k: substitute(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [substitute(v, values) for v in node]
    if isinstance(node, str):
        for key in ("image", "images", "image_base64", "images_base64", "mask", "mask_base64"):
            if node == "{" + key + "}":
                return values[key]
        return re.sub(r"\{(prompt|model|size)\}", lambda m: values[m[1]], node)
    return node


def body_for(cfg, prompt, size):
    mode, model = cfg["mode"], cfg["model"]
    if mode == MODES[0]:
        body = {"model": model, "prompt": prompt, "output_format": "png"}
        if size:
            body["size"] = size
        return body
    if mode == MODES[1]:
        return {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if mode == MODES[2]:
        return {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
    return substitute(json.loads(cfg["template"]), {
        "model": model, "prompt": prompt, "size": size,
        "image": "", "images": [], "image_base64": "", "images_base64": [],
    })


def image_file(path):
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise RelayError(f"找不到图片文件：{file_path}")
    suffix = file_path.suffix.lower()
    mime = EDITABLE_TYPES.get(suffix) or mimetypes.guess_type(file_path.name)[0]
    if mime not in EDITABLE_TYPES.values():
        raise RelayError("编辑图片目前支持 PNG、JPEG 和 WebP。")
    try:
        data = file_path.read_bytes()
    except OSError:
        raise RelayError(f"无法读取图片文件：{file_path}") from None
    if not data:
        raise RelayError(f"图片文件为空：{file_path}")
    if len(data) > IMAGE_LIMIT:
        raise RelayError("每张输入图片不能超过 50 MiB。")
    return file_path, mime, data


def image_inputs(image_paths, mask_path=""):
    if not isinstance(image_paths, list) or not image_paths:
        raise RelayError("请提供至少一张原图路径。第一张是要修改的原图，后续图片作为参考图。")
    if len(image_paths) > 16:
        raise RelayError("一次最多提供 16 张输入图片。")
    images = [image_file(path) for path in image_paths]
    mask = image_file(mask_path) if mask_path else None
    total_size = sum(len(data) for _, _, data in images)
    if mask:
        total_size += len(mask[2])
    if total_size > IMAGE_LIMIT:
        raise RelayError("所有输入图和遮罩图的总大小不能超过 50 MiB。")
    return images, mask


def data_uri(mime, data):
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def multipart(fields, files):
    boundary = "----RelayImage" + uuid.uuid4().hex
    chunks = []
    for name, value in fields:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"),
            b"\r\n",
        ])
    for name, filename, mime, data in files:
        filename = filename.replace('"', "_").replace("\r", "_").replace("\n", "_")
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            data,
            b"\r\n",
        ])
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def edit_payload(cfg, prompt, size, image_paths, mask_path=""):
    images, mask = image_inputs(image_paths, mask_path)
    mode = cfg["mode"]
    if mask and mode not in (MODES[0], MODES[3]):
        raise RelayError("当前接口格式不支持 mask_path，请移除遮罩图或改用 OpenAI Images/自定义 JSON。")
    if mode == MODES[0]:
        fields = [("model", cfg["model"]), ("prompt", prompt), ("output_format", "png")]
        if size:
            fields.append(("size", size))
        files = [
            ("image[]", path.name, mime, data)
            for path, mime, data in images
        ]
        if mask:
            files.append(("mask", mask[0].name, mask[1], mask[2]))
        return multipart(fields, files)
    if mode == MODES[1]:
        parts = [{"type": "text", "text": prompt}]
        parts.extend({
            "type": "image_url",
            "image_url": {"url": data_uri(mime, data)},
        } for _, mime, data in images)
        return json.dumps({
            "model": cfg["model"],
            "messages": [{"role": "user", "content": parts}],
        }, ensure_ascii=False).encode(), "application/json"
    if mode == MODES[2]:
        parts = [{"text": prompt}]
        parts.extend({"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode("ascii")}}
                     for _, mime, data in images)
        return json.dumps({
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        }, ensure_ascii=False).encode(), "application/json"
    values = {
        "model": cfg["model"],
        "prompt": prompt,
        "size": size,
        "image": data_uri(images[0][1], images[0][2]),
        "images": [data_uri(mime, data) for _, mime, data in images],
        "image_base64": base64.b64encode(images[0][2]).decode("ascii"),
        "images_base64": [base64.b64encode(data).decode("ascii") for _, _, data in images],
        "mask": data_uri(mask[1], mask[2]) if mask else "",
        "mask_base64": base64.b64encode(mask[2]).decode("ascii") if mask else "",
    }
    return json.dumps(substitute(json.loads(cfg["template"]), values), ensure_ascii=False).encode(), "application/json"


def first_image(result, cfg):
    if cfg["mode"] == MODES[3] and cfg["result_path"]:
        value = result
        for part in cfg["result_path"].split("."):
            value = value[int(part)] if isinstance(value, list) else value[part]
        return value
    for item in result.get("data", []):
        if isinstance(item, dict) and (item.get("b64_json") or item.get("url")):
            return item.get("b64_json") or item["url"]
    for candidate in result.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return inline["data"]
    for choice in result.get("choices", []):
        msg = choice.get("message", {})
        content = msg.get("content")
        for part in (msg.get("images") or []) + (content if isinstance(content, list) else []):
            link = part.get("image_url") if isinstance(part, dict) else None
            if link:
                return link["url"] if isinstance(link, dict) else link
        if isinstance(content, str):
            match = re.search(r"!\[[^\]]*\]\(([^)\s]+)\)", content)
            if match:
                return match[1]
            if content.strip().startswith(("https://", "http://", "data:image/")):
                return content.strip()
    raise RelayError("响应中未找到图片。请核对接口格式，或在自定义模式指定结果路径。")


def extension(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    return None


def generate(cfg, prompt, size=""):
    if not cfg["endpoint"]:
        raise RelayError("请先打开中转生图设置，填写端点、模型和密钥。")
    payload = json.dumps(body_for(cfg, prompt, size), ensure_ascii=False).encode()
    request = Request(endpoint(cfg), data=payload, headers={"Content-Type": "application/json"})
    if cfg["key"]:
        request.add_unredirected_header(cfg["header"], " ".join(filter(None, (cfg["prefix"], cfg["key"]))))
    data = read_http(request)
    if not extension(data):
        try:
            value = first_image(json.loads(data), cfg)
            if not isinstance(value, str):
                raise ValueError()
            if value.startswith(("https://", "http://")):
                data = read_http(Request(value), downloading=True)
            else:
                if value.startswith("data:"):
                    value = value.split(",", 1)[1]
                data = base64.b64decode("".join(value.split()), validate=True)
        except (ValueError, IndexError, KeyError, AttributeError, TypeError, binascii.Error):
            raise RelayError("无法解析图片，请核对返回格式和自定义结果路径。") from None
    suffix = extension(data)
    if not suffix:
        raise RelayError("返回内容不是受支持的 PNG、JPEG、WebP 或 GIF。")
    return save_image(cfg, data, suffix)


def save_image(cfg, data, suffix):
    folder = Path(cfg["output"])
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{suffix}"
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
        tmp = Path(file.name)
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def edit_image(cfg, prompt, image_paths, size="", mask_path=""):
    if not cfg["endpoint"]:
        raise RelayError("请先打开中转生图设置，填写端点、模型和密钥。")
    payload, content_type = edit_payload(cfg, prompt, size, image_paths, mask_path)
    request = Request(endpoint(cfg, operation="edit"), data=payload,
                      headers={"Content-Type": content_type})
    if cfg["key"]:
        request.add_unredirected_header(cfg["header"], " ".join(filter(None, (cfg["prefix"], cfg["key"]))))
    data = read_http(request)
    if not extension(data):
        try:
            value = first_image(json.loads(data), cfg)
            if not isinstance(value, str):
                raise ValueError()
            if value.startswith(("https://", "http://")):
                data = read_http(Request(value), downloading=True)
            else:
                if value.startswith("data:"):
                    value = value.split(",", 1)[1]
                data = base64.b64decode("".join(value.split()), validate=True)
        except (ValueError, IndexError, KeyError, AttributeError, TypeError, binascii.Error):
            raise RelayError("无法解析编辑结果，请核对接口格式或自定义结果路径。") from None
    suffix = extension(data)
    if not suffix:
        raise RelayError("编辑接口返回内容不是受支持的 PNG、JPEG、WebP 或 GIF。")
    return save_image(cfg, data, suffix)
