import json
import subprocess
import sys
from pathlib import Path

from config import load
from generate import RelayError, generate

TOOLS = [
    {"name": "open_settings", "description": "打开中转生图的本地设置窗口，让用户直接修改端点、密钥和模型。",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "generate_image", "description": "使用用户已配置的中转站生成一张图片。用返回的绝对路径在对话中展示图片。",
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "minLength": 1, "description": "图片描述"},
         "size": {"type": "string", "description": "可选，Images 接口或自定义模板使用，如 1024x1024"}},
         "required": ["prompt"], "additionalProperties": False}},
]


def tool_call(params):
    name = params.get("name")
    args = params.get("arguments", {})
    try:
        if name == "open_settings":
            gui = Path(__file__).with_name("settings.pyw").resolve()
            subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-B", str(gui)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            message = "已打开中转生图设置窗口。"
        elif name == "generate_image":
            prompt = args.get("prompt")
            size = args.get("size", "")
            if not isinstance(prompt, str) or not prompt.strip() or not isinstance(size, str):
                raise RelayError("请提供图片描述，尺寸可留空。")
            path = generate(load(), prompt, size)
            message = f"图片已保存。请展示此图片：\n{path.as_posix()}"
        else:
            raise RelayError("未知工具。")
    except RelayError as exc:
        return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    except Exception:
        return {"isError": True, "content": [{"type": "text", "text": "操作失败，请检查本地设置、图片目录和访问权限。"}]}
    return {"content": [{"type": "text", "text": message}]}


def serve():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            reply["id"] = msg["id"]
            method = msg.get("method")
            if method == "initialize":
                supported = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
                requested = msg.get("params", {}).get("protocolVersion")
                reply["result"] = {"protocolVersion": requested if requested in supported else supported[0],
                                   "capabilities": {"tools": {}},
                                   "serverInfo": {"name": "relay-image", "version": "1.0.0"}}
            elif method == "ping":
                reply["result"] = {}
            elif method == "tools/list":
                reply["result"] = {"tools": TOOLS}
            elif method == "tools/call":
                reply["result"] = tool_call(msg["params"])
            else:
                reply["error"] = {"code": -32601, "message": "Unknown method"}
        except (ValueError, KeyError, TypeError, AttributeError):
            reply["error"] = {"code": -32600, "message": "Invalid request"}
        print(json.dumps(reply, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    serve()
