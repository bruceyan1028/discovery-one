# Mac 本机助手

在 Mac 上安装并登录 Codex 或 Claude Code。首次双击本机构建的 `output/Discovery One Agent.app`。在 Discovery One 的「AI 对话」或 Copilot 中选择助手，点击「连接」，在系统弹窗核对来源和助手名称后授权。如果浏览器询问本地网络权限，请允许访问本机。服务停止后，页面提供「打开本机助手并重试」。启动链接只唤起应用，不包含问题、密钥或授权信息。

每个工作台来源的每个助手只保留最近一次授权，30 分钟有效。验证会实际发送「只回复 OK」，使用对应账号额度。验证和读取模型列表不会创建持久对话。点「断开」可以提前撤销授权。

## 网页搜索和资料范围

站内助手的普通问答、深度研究和本机助手都能在没有站内资料时回答、分析和制图。需要时可搜索公开网页。主动选中的站内摘要和引文用于补充上下文，站内编号按本轮资料顺序解析，网页来源以链接展示。可在问题中写明「不要联网」或「仅根据附件回答」。需要严格限于上次研究的某篇文章时，在站内助手中点「只问这条」。

站内助手使用 Exa 搜索。服务端配置 `EXA_API_KEY` 时使用搜索 API，否则使用 Exa 的公开 MCP 服务。Claude Code 可使用 Exa MCP、WebSearch 和 WebFetch，Codex 使用原生网页搜索。检索词会发送给相应服务，结果受网络、服务额度和模型能力影响。请勿在检索词中包含敏感信息。网页会话不开放终端命令、其他项目文件或个人插件。

## 继续同一段对话

在回答下方展开「在 Claude Code 中继续」或「在 Codex 中继续」，复制命令，在同一台 Mac 的终端运行。也可以在以下目录打开会话列表。

```sh
cd ~/.discovery-one/claude && claude --resume
cd ~/.discovery-one/codex && CODEX_HOME="$HOME/.discovery-one/codex-home" codex resume
```

Claude Code 将记录写入其项目目录，名称以 Discovery One 开头。Codex 使用独立的 `CODEX_HOME`。网页续聊需重新授权或保持连接。只有同一工作台来源与同一助手才能使用对应的本机续聊凭据。新建对话会开启独立会话。删除网页历史或断开连接会保留 CLI 记录，请在本机另行管理。终端中新增的消息不会自动同步到网页历史。

旧助手未保存的 CLI 记录无法追溯恢复。旧版对话或本机记录丢失时，下一轮会从网页中同一对话最近 12 轮的问答文本建立新会话。站内助手按当前对话带入最近 30 轮、合计约 4.8 万字符内的问答和引文。不同助手各自保存历史。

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

输入框的回形针、拖放与粘贴支持单轮附件。最多 5 个，原始文件合计 6 MB。支持 PNG、JPEG、WebP、文本、Markdown、CSV、JSON、常用代码、DOCX 和具有文字层的 PDF。PDF 限 60 页，文档合计限 6 万字。图片需要所选模型支持视觉输入。文档按纯文本发送，排版和内嵌图片不保留。文件只发送给当前选择的助手。切换助手、新建会话或成功发送会清空附件。网页历史保存文件名和问答。本机 CLI 的会话记录可能包含附件内容，包括文档文本和图片。使用外部模型前请确认资料允许交给对应服务商。

本机启动器必须与当前版本配套。更新后退出旧的本机助手进程，再打开新构建的应用。每台电脑独立授权，不分发本机构建产物。
