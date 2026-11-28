# 中转生图

中转站大语言模型调用生图模型插件（Windows Codex MCP 插件），由你自己填写中转站端点与 API Key，即可在 Agent 对话中调用任意兼容的生图模型，并把图片保存到本机。支持 OpenAI Images / Chat Completions / Gemini / 自定义 JSON 四种请求格式，兼容 Bearer、x-api-key 与 Gemini 鉴权头，自动解析 Base64、data URI 或图片 URL 响应；密钥经 Windows DPAPI 加密保存，不进仓库、不写日志。纯 Python 标准库实现，无需安装依赖。

![中转生图生成的小黄鸭吃包子示例](assets/duck-eating-bao.png)

## 功能

- 设置窗口可编辑 API 端点、API Key、模型名和图片保存目录。
- 支持 OpenAI Images、Chat Completions、Gemini 和自定义 JSON 请求。
- 支持常见 Bearer、`x-api-key` 和 Gemini API Key 请求头。
- 自定义请求模板支持 `{prompt}`、`{model}`、`{size}` 占位符。
- 自动解析 PNG、JPEG、WebP、GIF 的 Base64、data URI 或图片 URL 响应。
- API Key 和连接设置使用 Windows DPAPI 加密，保存在当前 Windows 用户的本地配置目录。

当前为同步请求，每次保存响应中的第一张图片。需要异步任务轮询、请求签名、参考图上传或专有协议的服务需要扩展适配。

## 环境要求

- Windows 10 或更新版本。
- 支持插件和 MCP 的 Codex。
- Python 3.8 或更高版本，安装时需包含 Tk。
- 建议安装 Node.js 18 或更高版本。插件会优先使用 Node 内置的 `fetch` 发起网络请求，在没有 Node 时回退到 Python 标准库。

插件不需要额外安装 Python 包。

## 安装

下载或克隆本项目，在 PowerShell 中进入项目根目录，运行：

```powershell
codex plugin marketplace add .
codex plugin add relay-image@local-image-tools
```

若本机已经配置过同名 marketplace，请先在 Codex 插件设置中移除旧的“本地生图工具”来源，再添加此目录。

## 配置与使用

1. 在 Codex 对话里输入“打开中转生图设置”。
2. 选择服务商对应的接口格式，填写 API 端点、API Key 和服务商提供的模型名。
3. 点击“保存设置”。
4. 在对话里描述需要生成的图片，例如“用中转生图生成一张雨夜街景”。

也可以手动运行设置窗口。克隆本项目后，在项目根目录双击 `plugins/relay-image/settings.pyw`。或者在 PowerShell 进入插件目录后执行：

```powershell
pythonw .\settings.pyw
```

生成的图片保存在设置窗口指定的目录，默认是当前用户的“图片\中转生图”。

## 接口设置

### OpenAI Images

填写图片生成端点。填入服务商的 API 基础地址或以 `/v1` 结尾的地址时，插件会补全 `/images/generations`。请求包含模型、提示词和 PNG 输出格式。可选尺寸会作为 `size` 一并发送。

### Chat Completions

填写兼容 OpenAI Chat Completions 的端点。只填主机名或以 `/v1` 结尾的基础地址时，插件会补全 `/chat/completions`。服务商的模型需要能在聊天响应中返回图片。

### Gemini

可填写完整的 `generateContent` 端点，或填入服务商主机名、`/v1beta` 或 `/v1` 基础地址。基础地址会按当前模型补全 Gemini 路径。插件会使用 `x-goog-api-key` 鉴权头。

### 自定义 JSON

填写完整的同步 POST URL。在“高级设置”中填写请求 JSON 模板。比如，服务商要求使用 `engine` 字段传模型，并将提示词放在 `input.text`：

```json
{
  "engine": "{model}",
  "input": {
    "text": "{prompt}"
  }
}
```

假设响应为 `{"output":[{"image":"..."}]}`，结果路径填写 `output.0.image`。结果可以是图片 URL、Base64 字符串或图片 data URI。服务直接返回图片文件时，结果路径可留空。

## 设置存储

Windows 会用当前用户的 DPAPI 加密配置文件，位置为：

```text
%LOCALAPPDATA%\RelayImage\settings.dat
```

配置文件不会写入本项目目录，也不会提交到 Git。密钥不会被插件写入日志或请求 URL。

## 排错

- **401**：检查 API Key、请求头和鉴权前缀。
- **403**：检查账号权限、模型权限和服务商访问规则。
- **404**：核对完整端点路径及服务商要求的模型名称。
- **429**：检查额度或服务商限流。
- **5xx**：查看服务商返回的错误信息，确认对应模型线路可用。
- **响应中没有图片**：确认接口格式和模型确实返回图片。自定义响应使用“自定义 JSON”模式并填写结果路径。
- **设置窗口打不开**：确认已安装带 Tk 的 Python，并使用 Python 启动 `settings.pyw`。

## 开发目录

```text
.agents/plugins/marketplace.json       本地 marketplace 清单
plugins/relay-image/.codex-plugin/     插件元数据
plugins/relay-image/.mcp.json          MCP 服务启动配置
plugins/relay-image/server.py          MCP 工具入口
plugins/relay-image/settings.pyw       设置窗口
plugins/relay-image/config.py           DPAPI 加密配置
plugins/relay-image/generate.py         请求、响应解析和图片保存
assets/duck-eating-bao.png              插件生成的示例图片
```

## 许可证

本项目使用 MIT License，详见 [LICENSE](LICENSE)。
