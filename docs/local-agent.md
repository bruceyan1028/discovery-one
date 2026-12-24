# Mac 本机助手

在 Mac 上安装并登录 Codex 或 Claude Code。首次双击本机构建的 `output/Discovery One Agent.app`。在 Discovery One 的「AI 对话」或 Copilot 中选择助手，点击「连接」，在系统弹窗核对来源和助手名称后授权。如果浏览器询问本地网络权限，请允许访问本机。服务停止后，页面提供「打开本机助手并重试」。启动链接只唤起应用，不包含问题、密钥或授权信息。

每个工作台来源的每个助手只保留最近一次授权，30 分钟有效。验证会实际发送「只回复 OK」，使用对应账号额度。点「断开」可以提前撤销授权。问题、主动选中的摘要、引文及同助手的最近 12 轮对话会交给本机 CLI。工具、联网检索、项目文件读取均关闭。编号按本轮资料顺序解析，链接由浏览器从原始文章索引补齐。未提供网址的资料保留纯文本编号。

## 开发与打包

在仓库根目录使用 Python 3.13 和 uv 构建。生成的启动器绑定本机工作树和虚拟环境路径，移动目录后需重新构建。仅限本机使用，未做公证分发。

```sh
uv venv --python 3.13 .venv
uv pip install -r requirements-agent.txt
.venv/bin/python -m unittest discover -s tests/mac_agent
.venv/bin/python scripts/build_agent_mac.py
```

默认使用隔离配置。若明确允许 Claude CLI 使用个人设置，可在构建启动器时设置环境变量 `DISCOVERY_CLAUDE_USER_SETTINGS=1`。请核实其 API 地址及网络可达性。助手仅监听 127.0.0.1 的 18743 端口，仅允许开发工作台的精确来源。预览时使用独立的本地测试入口，不要在正式助手上放宽来源限制。

## 模型与附件

交互参考 Obsidian Copilot 的 [Agent 设置](https://docs.obsidiancopilot.com/agents/)、[模型与推理强度](https://docs.obsidiancopilot.com/models-and-parameters/)和[上下文与附件](https://docs.obsidiancopilot.com/context-and-mentions/)。

在对话顶部选择 Codex 或 Claude Code，点击「连接」并授权。随后可以在输入框下方选择模型。助手从当前安装的 Codex CLI 模型目录或 Claude Code 初始化响应提取可选模型与推理强度。Codex 会匹配目录中可见的默认模型和推理强度。Claude 的默认项由 CLI 解析。目录外的参数会被拒绝。重新连接可以刷新目录。

输入框的回形针、拖放与粘贴支持单轮附件。最多 5 个，原始文件合计 6 MB。支持 PNG、JPEG、WebP、文本、Markdown、CSV、JSON、常用代码、DOCX 和具有文字层的 PDF。PDF 限 60 页，文档合计限 6 万字。图片需要所选模型支持视觉输入。文档按纯文本发送，排版和内嵌图片不保留。文件只发送给当前选择的助手。切换助手、新建会话或成功发送会清空附件。对话记录可包含文件名、提问和回答，不保留文件本体。使用外部模型前请确认资料允许交给对应服务商。

本机启动器必须与当前版本配套。更新后退出旧的本机助手进程，再打开新构建的应用。每台电脑独立授权，不分发本机构建产物。
