# Discovery One 站内研究与对话

第一次接触 Harness，可以从[第一课 · 限定来源时，模型究竟看到了什么？](harness-01-context.md)开始。离线实验不需要密钥。

## 从哪里提问

- 在主导航选择「AI 对话」打开**独立页面**，也可以在工作台地址后添加 `#/ai`。本地默认路径是 `/app/#/ai`。GitHub Pages 直接发布工作台时使用 `/discovery-one/#/ai`，镜像整个 Dev 站点时使用 `/discovery-one/app/#/ai`。从工作台进入后，可以用浏览器后退返回原视图。
- **对话历史**位于主导航与阅读区之间。点击历史栏或右侧对话区会自动收起主导航，左侧箭头可重新展开。窄屏上点顶部的时钟图标查看历史，点菜单图标打开主导航。对话页和 Copilot 会随工作台一起切换浅色、深色和系统主题。
- 点击工作台右下角的 **Copilot**，在桌面端可一边阅读一边提问。在站内助手和本地检索中，空白新对话会跟随当前文章。输入文字后锁定已选资料，点标签上的 × 可移除。也可以先划选文字再打开面板，或点击「引用划选」。使用 Codex 或 Claude Code 时需手动添加资料或引文。拖动左边缘或用方向键调整面板宽度，双击或按回车恢复默认宽度。窄屏可关闭面板回到原文。
- **切换视图**时，在独立页面点击右上角的 Copilot 即可停靠，在面板顶部点击全屏按钮可回到独立页面。两处共用草稿、当前对话与生成进度。可在「最近对话」中搜索和删除本机记录，或用 Ctrl + K（macOS 用 ⌘ + K）聚焦历史搜索。

空白侧栏的「最近对话」可继续上次的讨论，「相关资料」可添加资料，「快捷提问」只填入草稿。输入 `@` 可选择最多三条资料。输入 `/` 可查看当前助手支持的快捷操作。Enter 发送，Shift + Enter 换行。切换视图或收起 Copilot 时，正在生成的回答会继续。要中断本轮，请点击「停止」。已发出的模型请求仍可能计费。

## 在 Dev 和 GitHub Pages 使用模型

在 [Dev 工作台](https://discovery-one-dev.modelbest.co/app/#/ai) 左侧「设置」上方打开「AI 对话」，点击「飞书登录」。登录后回到原标签页，普通问答和深度研究都使用工作台模型。阅读文章时也能用 Copilot 提问。模型能读取当前工作台的公开资料，无法访问个人电脑上的命令行工具。

[GitHub Pages](https://bruceyan1028.github.io/discovery-one/#/ai) 默认在浏览器内检索。需要使用模型时，请先确认当前网络可以访问 Dev。

1. 在已登录的 Dev 对话页点「连接 GitHub Pages」，选择「生成并复制连接码」。
2. 回到 Pages，点「连接 Dev」，粘贴连接码，选择「确认连接」。浏览器可能会请求本地网络访问权限。
3. 确认显示「已连接 Dev」后再发送问题。问题、选定的资料、引文和本轮所需的对话历史将发往 Dev，使用该账号的问答额度。两端快照更新时间可能不同。

连接码有效期为 30 分钟，请勿分享。重新生成会使旧码失效。点「断开」或刷新 Pages 会清除当前页面的连接状态。断开后重新使用本地检索。

### 连接 Mac 上的 Codex 或 Claude Code

在登录后的 Dev 对话页选择助手，点击「连接」，在 Mac 上确认授权。详见[本机助手](local-agent.md)。

## 根据输入框判断可用能力

| 输入框显示 | 查询范围与结果 |
| --- | --- |
| 深度研究 | 模型规划检索、筛选站内资料、生成带编号引用的回答。展开「研究过程」可查看关键词、候选数、读取结果与执行路径。 |
| 普通问答 | 使用同一 API。模型可按需调用站内检索、频道、实体、简报和统计等只读工具。 |
| Codex 或 Claude Code | 通过本机命令行向对应服务提问，只使用问题、所选上下文和同一会话的历史。当前仅提供只读问答。 |
| 本地检索 | 未连接 Dev 的 GitHub Pages、纯静态站点，或页面加载时未检测到可用的问答 API 和模型。浏览器从当前已加载的快照中摘录最多四条资料。显示「示例索引」时用的是内置样例。 |

站内助手的两种模式共用站内配置的模型。标有「模拟」时用于体验流程，回答来自模拟服务。新对话在独立页默认深度研究，在侧栏默认普通问答。切换视图时保留已有草稿和主动选择的模式。

在站内助手中，可先问「AI Agent 调用工具时，如何控制权限？」。如果最新回答包含 `[2]`，点击编号 2 的来源卡上的「只问这条」，在填好的限定语后续写「哪些环节需要人工参与？」。有原文链接时，点击编号可打开原文。深度研究会优先保留 `@` 指定的资料，也可能查找其他来源。需要严格限定时，用「仅根据 [2] 回答」这样的追问。

### 静态站点如何检索

[本地检索](../web/src/lib/localResearch.ts)只使用浏览器当前加载的资料。检索时按以下顺序确定范围，命中一种后就不再扩大。

1. 带编号的追问使用上一轮来源编号对应的记录。编号无效或记录已不在快照中时，会提示重新选择。
2. 指定了 `@` 资料或添加了「当前资料」时，只返回这些记录。
3. 只有划选引文时，在标题、原始标题或摘要中查找这段文字。正文里的段落可能没有收录在快照中。
4. 其他问题按关键词匹配标题、来源和摘要。结果展示原有摘录，缺少摘要时会标明只有标题。

本地检索不会把问题或引文发送给后端，不会抓取链接、调用模型、运行 LangGraph 或生成 LangSmith 追踪。它可以用来查找资料和回看来源。需要模型对比、归纳资料时，按下一节启动 API。

## 本地运行

从新检出的仓库根目录运行。以下命令将预览站点放到单独的目录，保留仓库中的静态快照。使用默认演示数据库时，请确认当前环境没有指向生产库的 `DB_URL`。

```sh
make install
export SITE_DIR=.local/harness-preview
make web-app
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli export
make api
```

打开[本地工作台](http://127.0.0.1:8080/app/)，配置模型后刷新[独立对话页](http://127.0.0.1:8080/app/#/ai)，或启动前在本机环境中填写 `LLM_BASE_URL`、`LLM_MODEL` 和必要的 `LLM_API_KEY`。工作台已保存的设置优先。服务端将 `/chat/completions` 拼到模型基址后，使用列表里的第一个模型。需支持 SSE 流式文本。普通问答若遇到工具参数被拒绝，会尝试一次无工具问答。

模型调用沿用管理接口鉴权。默认本机演示模式允许回环访问，其他部署请显式设置 `ADMIN_TOKEN` 并使用 HTTPS。不要把管理令牌分发给普通访客，也不要将免令牌的本机演示接口反向代理到公网。页面加载时会检查同源 `/api/health` 返回的 `harness_enabled` 和 `llm_enabled`。在 GitHub Pages 上会直接使用本地检索。

### 可选的本机 Codex 与 Claude Code

在 macOS 上安装并登录可信的原生 CLI。若要使用本机助手，在上面的演示环境中将 `make api` 换成以下命令。只需要一个助手时可只填 `codex` 或 `claude`。

```sh
DISCOVERY_LOCAL_AGENTS=codex,claude .venv/bin/python -m app.cli serve-api --host 127.0.0.1 --port 8080
```

- 默认关闭。只接受同源回环直连，沿用管理接口鉴权，需要 macOS 的 `sandbox-exec`。不支持转发请求、脚本包装器和公开静态站点。`/api/health` 的 `local_agents` 只报告已启用且找到可执行文件的助手，不保证登录与网络可用。`llm_simulated` 标识站内配置的 `local-simulation` 模型。
- Codex CLI 只读使用已有的 `~/.codex/auth.json`，忽略用户工程配置。若 Claude Code 的登录依赖其用户设置，可在确认信任该配置及其服务地址后额外设置 `DISCOVERY_CLAUDE_USER_SETTINGS=1`，授权 Claude CLI 读取 `~/.claude/settings.json`。请勿把登录文件、密钥或令牌复制到前端或仓库。
- 选择助手并发送后，会消耗对应账号额度。`POST /api/ai/agent-stream` 接收 `agent`、`question`，以及可选的 `mentions`、`quote` 和 `history`。服务端只向所选 CLI 提供本轮问题、显式添加的引文与资料摘要、同一助手当前会话最近十二轮问答（每轮回答最多 2000 字）。不读取桌面会话，不自动携带当前文章，不执行工作区任务。每轮使用独立临时目录。
- 每个 API 进程同时处理一条本机助手请求，最长等待 120 秒。前端先显示执行进度，再一次显示完整回答。失败时保留草稿，不会切换助手代答。启用追踪时，失败提示会附本轮追踪 ID。可以在 LangSmith 的 `agent.codex` 或 `agent.claude` 节点查看脱敏分类，如 `failure_network`、`failure_login`、`failure_limit` 或 `failure_timeout`。缺少明确错误时仅标记 `failure_cli`，不上传原始错误。请检查本机网络、代理、CLI 版本和登录状态。

## 研究步骤与限制

以下限制适用于站内助手。演示数据库使用合成样例，链接只作占位。

1. 模型规划最多三组关键词和可选日期。每组至多三个词，任一词匹配标题或摘要即可。按北京时间筛选，每组最多取最新五条，按记录 ID 去重。候选数并非全库总量。
2. 模型从候选列表里挑选需要核对的资料。应用最多读取四条，优先保留指定记录。只读本地缓存，每条最多 3500 字正文，缺失时标明使用摘要。不会触发外部抓取、平台登录、转写或修改 MCP 的公开返回内容。
3. 模型依据本轮资料生成回答。最终答案中的数字引用由服务端按入选资料核对，无效编号标为「来源未核实」。编号有效不保证结论正确，请对照原文。无结果、无关结果和检索失败分开处理。
4. 上一轮编号与记录 ID 的对应关系由浏览器传回，服务端重新查库获取资料和链接。两种模式中的「仅根据 [2]」都会走限定研究，跳过关键词检索和模型筛选，只读取该条记录。送给模型的输入不含旧问答、划选引文或额外的 @ 资料。记录失效或编号缺失时停止。也可用「仅根据 [1][2]」限定多条。自然语言识别覆盖有限，建议使用「只问这条」或上述句式。
5. 研究在步骤间和接收文本时检查 180 秒预算，阻塞中的模型请求另有 90 秒套接字超时。普通问答最多五轮模型调用、十二次工具调用，只开放 `app/qa_agent.py` 列出的只读操作。

## 数据与隐私

- 在 API 模式下，模型会收到问题、引文、相关资料及有限上下文。普通问答最多使用最近十二轮，研究最多四轮。资料内容按不可信文本处理，模型无法指定服务地址、任意网页或写入操作。
- 站内助手、模拟模型、本地检索、Codex、Claude Code 使用独立的浏览器 localStorage 键，各保留最多二十段会话，每段最近三十轮。切换到 API 模式不会把本地检索历史发送给模型。记录包括问题、回答、用户引文、资料 ID、研究步骤与来源信息，不额外保存检索正文或模型内部思考。共享浏览器的其他使用者可见这些内容，可在「最近对话」中删除。没有跨设备同步。
- 模型密钥由服务端已有的模型配置读取。对话接口不接收模型密钥或基址。网关错误仅返回通用提示。

## 接口

`POST /api/ai/ask-stream` 接收 JSON。需鉴权时使用 `Authorization: Bearer <ADMIN_TOKEN>`。最小请求只需 `question`，省略 `mode` 默认为 `chat`。指定编号的研究追问示例如下。

```json
{
  "mode": "research",
  "question": "仅根据 [2] 解释哪些环节需要人工参与",
  "quote": "",
  "mentions": [],
  "history": [
    {
      "question": "两家公司的智能体方案有哪些差别？",
      "answer": "第一份资料提到策略层 [1]，第二份提到人工审批 [2]。",
      "sources": {"1": "demo-001", "2": "demo-002"}
    }
  ]
}
```

用 SSE 的 `data` 字段传输 JSON。研究的 `step` 按 `index` 覆盖状态。普通问答发送 `tool`、`tool_result` 和可选的 `notice`。两者都用 `delta` 输出临时文本，只有收到 `done` 才可保存，并以最终 `answer` 替换临时片段。研究结果还包含 `research.steps`、`sources`、`found` 和 `seconds`。遇到 `error` 或提前断流时丢弃临时结果。

## 在 LangGraph 中查看执行进度

独立页和 Copilot 都只提交问题、对话模式、引用和历史。后端默认用 LangGraph 调度。页面高亮当前步骤，完成后展开「问答过程」或「研究过程」可查看实际路径和每一步的耗时。只有 API 模式会执行图，纯静态 Pages 的本地检索不会生成线程。

- [普通问答](../app/chat_flow.py)从 `chat_model` 开始。需要查询资料时进入 `chat_tools`，再回到模型处理结果。若模型拒绝工具参数，会禁用工具再试一次。`done.workflow.durations_ms` 按访问顺序保存时长，同一节点多次执行时各自计时。
- [深度研究](../app/research_flow.py)按下面的条件路径运行。限定来源的追问会直接读取已选资料。开发者可通过 API 显式指定 `engine: "native"` 做研究流程回归。省略该字段时，研究请求现在默认使用 `langgraph`，会在原有 SSE 事件之间增加 `workflow` 事件。

```mermaid
flowchart LR
    scope[范围] -->|未限定| plan[规划] --> search[检索]
    search -->|有候选| select[筛选]
    select -->|有入选资料| read[阅读]
    scope -->|限定上一轮编号| read
    read --> report[作答] --> citations[核对引用]
    search -->|无候选| empty[说明缺少资料]
    select -->|没有相关资料| empty
```

- 请求字段 `engine` 可选 `langgraph` 或 `native`。LangGraph 在进入节点时发送 `{"type":"workflow","engine":"langgraph","nodes":["scope","plan"]}` 这样的累计路径。两种引擎都在 `done.research.workflow` 中给出实际路径。展开研究过程，可查看 `elapsed_ms` 对应的各节点耗时。总耗时还包括节点间的调度，流式步骤的计时包含等待下游读取的时间。普通问答不传 `engine`。
- 在 LangSmith 中按回答的追踪 ID 打开记录。根记录输出包含 `langgraph` 和 `workflow_nodes`。LangGraph 模式中，展开 `workflow.search` 可逐次查看 `research.search`，展开 `workflow.report` 可查看首个模型片段的到达时间和网关返回的用量。显式调用 `native` 时保留原来的单层业务步骤。限定来源时应看到 `searches=0`，作答时 `history_messages=0`。
- [调度代码](../app/research_flow.py)中的 LangGraph 负责分支和终止。每轮在独立的内存检查点中只记录调度状态。节点通过 `interrupt` 请求当前步骤，由原有 SSE 生成器执行，再通过 `Command(resume=...)` 交回布尔结果。这样恢复节点时不会重复调用模型，取消流时能关闭正在运行的生成器。请求结束后不支持跨进程恢复。
- 调用图时关闭 SDK 自动追踪，保留显式的脱敏步骤。密钥只放在 API 进程中。要离线查看实际图结构，在安装依赖后从项目根目录运行下列命令。

```sh
LANGSMITH_TRACING=false .venv/bin/python -c 'from app.research_flow import build_graph; print(build_graph().get_graph().draw_mermaid())'
```

## 回归验证

```sh
.venv/bin/ruff check app tests scripts
LANGSMITH_TRACING=false .venv/bin/python -m pytest tests/test_local_agents.py tests/test_chat_flow.py tests/test_graph_driver.py tests/test_graph_monitor.py tests/test_graph_workflow.py tests/test_graph_isolation.py tests/test_research_harness.py
(cd web && npm ci && node --test tests/*.test.mjs && npm run build)
```

## 本地 Studio 和只读进度页

开发时可以启动独立的 LangGraph Agent Server。建议使用独立的 Python 3.13 环境，在仓库根目录运行下列命令。Studio 只加载[控制图](../app/studio_graphs.py)，不需要模型或 LangSmith 密钥。

```sh
uv venv --python 3.13 .venv/studio-env
uv pip install --python .venv/studio-env/bin/python "langgraph-cli[inmem]" "langgraph>=1.3.6,<2"
PYTHONPATH="$PWD" PYTHON_DOTENV_DISABLED=1 LANGGRAPH_CLI_NO_ANALYTICS=1 LANGGRAPH_NO_VERSION_CHECK=1 .venv/studio-env/bin/langgraph dev --host 127.0.0.1 --port 18656 --no-browser --no-reload
```

在另一个终端运行 `.venv/bin/python -m scripts.graph_monitor --port 18657 --graph-port 18656`。给工作台的 **API 进程** 设置 `DISCOVERY_STUDIO_PORT=18656` 后重新启动 API，打开[本地进度页](http://127.0.0.1:18657/)并在工作台提问。进度页默认跟随最新线程。点击某条记录可固定查看，再勾选「跟随最新」可恢复。也可以从进度页进入 Studio，选择 `chat` 或 `research` 浏览线程。每次提问对应一个线程。LangSmith 开启时，线程 ID 就是回答下的「追踪 ID」。

[驱动程序](../app/graph_driver.py)在 API 内执行每个步骤，同时把路由决策同步到本机 Agent Server 的同一张图。图停在 `interrupt` 时，工作台正在执行这个步骤，程序会自动恢复。请在独立线程中做手动调试。模型和工具只在 API 内调用一次。Studio 只接收随机 ID、图名、状态和固定路由值，不接收对话内容、资料或工具参数。检查点位于本机的 `.langgraph_api/`。只读进度页和 Studio 服务均应仅监听回环地址。关闭同步只需清空 `DISCOVERY_STUDIO_PORT` 并重启 API。同步不可用时，问答仍在 API 内继续。

## LangSmith 全链路追踪

在运行工作台的 Python API 环境或其本地 `.env` 中配置。GitHub Pages 静态站不执行模型或追踪代码，切勿把密钥放入 Vite 变量、Pages 构建或前端设置。

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=discovery-one-github
```

把 API Key 填入本机受保护的配置文件或部署环境的密钥管理器。按工作区需要设置 `LANGSMITH_ENDPOINT`（对应区域的 API 地址）和 `LANGSMITH_WORKSPACE_ID`。安装本分支依赖后，在仓库根目录用同一组环境变量检查连接。

```sh
# 如果已将环境变量注入进程，直接运行 python -m scripts.langsmith_check
uv run --no-project --env-file .env .venv/bin/python -m scripts.langsmith_check
```

检查会写入一条带有子步骤的合成记录 `discovery.check`，再按 ID 读回。它不访问业务库或模型。仅有写入权限时，可由具备读取权限的人在项目中按打印的 ID 核对。修改配置后重新启动 API 服务。

打开页面发送一次普通问答和一次深度研究，在回答下展开「追踪 ID」。在 LangSmith 的 Tracing 项目中按该 ID 查找对应的执行记录。页面 ID 在 SDK 排队时生成，后台网络错误或采样可能导致该记录未入库。追踪 ID 随回答保存在当前浏览器中，追问时不会发送给模型。默认的 `python -m scripts.harness_demo` 离线实验始终关闭追踪。

| 执行节点 | 可核对的数据 |
| --- | --- |
| `discovery.chat`、`discovery.research` | 一次提问的总耗时、回答长度、工具调用或入选资料数量 |
| `context`、`research.scope` | 历史消息条数、引用范围 |
| `workflow.chat_model`、`workflow.chat_tools` | 每轮模型决策和工具执行的次序与时长 |
| `agent.codex`、`agent.claude` | 本机 CLI 调用耗时、输入字节数、输出长度和可用的用量统计。上层为 `workflow.chat_model`。 |
| `chat.model`、`tool.*` | 模型请求轮次、是否启用工具、允许的工具名称及执行结果 |
| `research.plan`、`research.search`、`research.select` | 检索规划、每次检索的结果数、筛选调用 |
| `research.read`、`research.report`、`research.citations` | 正文长度、是否退回摘要、生成阶段和有效或无效的引用次数 |

流式模型节点记录首次收到文本或工具片段的时间。只统计网关返回的用量。若网关支持 `stream_options.include_usage`，可设置 `DISCOVERY_STREAM_USAGE=true` 主动请求用量。没有回传时留空。

各节点按实际执行创建。失败步骤标记为 `step_failed`，中断标记为 `cancelled`。在普通问答中限定编号时，查看 `research.scope` 的 `exclusive` 和 `research.report` 的 `history_messages`，即可检查实际进入研究步骤的历史条数。 追踪只发送固定步骤名、随机 ID、时间、计数和状态。不会向 LangSmith 上传问题与回答原文、历史文本、系统提示词、检索词、工具参数与结果原文、附件、模型配置、账户标识或异常原文。模型接口仍按原业务流程接收必要上下文。关闭追踪可设置 `LANGSMITH_TRACING=false`。缺少密钥时，问答仍可正常使用。
