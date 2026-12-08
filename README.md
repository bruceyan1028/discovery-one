# Discovery One · AI 资讯聚合与行业情报平台

**一站看懂 AI 行业：聚合多平台信息，发现重要变化，持续追踪你关心的方向。**

中文 | [English](README.en.md)

[![Discovery One](.github/assets/readme-cover-v10.png)](https://bruceyan1028.github.io/discovery-one/)

[![在线演示](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E6%BC%94%E7%A4%BA-Live_Demo-2EA44F?style=for-the-badge&logo=githubpages&logoColor=white)](https://bruceyan1028.github.io/discovery-one/)

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Self Hosted](https://img.shields.io/badge/Self--Hosted-Docker-2496ED?logo=docker&logoColor=white)](#quick-start)
[![MCP](https://img.shields.io/badge/Agent_Access-MCP_%2B_REST-111827)](#api-mcp)

Discovery One 是面向 AI 从业者的**可自托管资讯聚合与行业情报平台**。将分散在新闻网站、技术博客、论文、开源社区、社交平台、视频与播客中的信息汇聚到一个工作台，通过 AI 辅助筛选、分类与评分，生成日报和周报，并按主题、机构与实体检索相关动态。

按自己的关注方向配置频道与信源，通过**飞书、Webhook 或邮件**接收简报，也可以通过 **MCP / REST API** 将信息接入 AI 助手和自动化工作流。

**[体验静态演示](https://bruceyan1028.github.io/discovery-one/) · [快速开始](#quick-start) · [接入信源](#sources) · [连接 AI 助手](#api-mcp) · [文档](#documentation)**

> 演示站展示界面与示例内容；实时采集、后台任务和服务端配置需要自行部署。当前模型、开源项目、融资与产品看板使用示例数据，尚未接入实时数据服务。

## 你可以用它做什么

| 能力 | 带来的价值 |
| --- | --- |
| **多平台资讯聚合** | 集中浏览公开新闻、博客、论文、开源项目与社交动态，减少在多个网站间切换。视频和播客可通过适配的 API 或 feed 接入条目信息。 |
| **AI 日报与周报** | 对采集内容进行分类、相关性判断与重要性评分，按时间窗口生成简报，保留原文链接以便深入阅读。模型服务可选。 |
| **自定义主题频道** | 用专属信源、主题、地区和排除规则组织内容，围绕研究方向、产品领域或业务线建立自己的信息视图。 |
| **机构与实体追踪** | 通过 API / MCP 按实体和时间检索动态，查看已识别实体的近期信息，辅助跟踪公司与技术方向。 |
| **数据看板** | 提供模型、开源项目、融资与产品的展示视图；当前为示例数据，便于预览产品结构与扩展数据接入。 |
| **自定义信源** | 输入 URL 探测可用来源，试采后保存配置；支持 OPML 导入，迁移已有 RSS 订阅。 |
| **定时推送** | 支持飞书卡片、通用 Webhook 和 SMTP 邮件，让简报进入日常工作渠道。 |
| **自托管与开放接口** | 本地 SQLite 或 Docker + MySQL 部署；通过 REST API 和只读 MCP 工具查询资讯、频道、简报与实体。 |

适合研发人员跟进论文和开源项目，产品团队了解模型与应用更新，也适合战略、投资和业务团队整理行业动态与公司信息。

## 从信息到简报

```mermaid
flowchart LR
    A[多平台公开信源] --> B[采集与去重]
    B --> C[分类、相关性与评分]
    C --> D[主题频道与实体检索]
    D --> E[日报与周报]
    E --> F[网页工作台]
    E --> G[飞书 / Webhook / 邮件]
    D --> H[MCP / REST API]
```

每条资讯保留来源与原文链接。频道还记录收录原因，方便调整规则，让后续简报更贴近你的关注方向。

<a id="sources"></a>
## 聚合哪些信息

平台覆盖范围取决于信源提供的公开接口、feed 和页面结构。当前采集器支持：

| 接入方式 | 典型内容 | 配置要求 |
| --- | --- | --- |
| RSS / Atom | 新闻、技术博客、论文更新、播客条目 | 可访问的 feed URL |
| JSON API | 开源项目、社区或其他结构化列表 | 接口地址与字段映射 |
| HTML 列表 / Sitemap | 网站新闻页、发布记录、文章列表 | 列表选择器或 URL 过滤规则 |
| X 官方 API | 账号公开动态 | `X_BEARER_TOKEN` |
| YouTube Data API | 频道视频标题、描述与链接 | `YOUTUBE_API_KEY` 与频道 ID |
| Jina Reader / Playwright（可选） | 需要渲染的公开列表页 | 相应服务或浏览器依赖 |

视频、播客接入以条目信息为主，当前不提供音视频下载或自动转写。具体站点是否可用，需要结合接口权限与试采结果确认。配置方法见 [信源文档](docs/sources.md) 和 [论文与 X 接入](docs/paper-and-x.md)。

<details>
<summary><strong>接入自己的信源与 RSS 订阅</strong></summary>

完成本地安装后，在仓库根目录探测一个 URL：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news
```

将示例 URL 替换为目标网站。检查返回的候选结果，再试采选中的候选项，例如编号 `0`：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --trial 0
```

确认来源条款与试采结果后，保存并启用：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --save 0 --confirm-license --enable
```

也可以批量导入已有 OPML 订阅：

```bash
.venv/bin/python -m app.cli sources opml feeds.opml --out sources.opml.json
.venv/bin/python -m app.cli sources apply sources.opml.json --dry-run
.venv/bin/python -m app.cli sources apply sources.opml.json
```

详见 [信源接入](docs/onboarding-agent.md) 与 [频道规则](docs/channels.md)。

</details>

<a id="quick-start"></a>
## 快速开始

### Docker 部署

需要 Git、Docker Compose v2、Make，以及 **Node.js 22.12+ 和 npm**。当前 Docker 镜像使用预先构建的前端，因此需要先运行 `make web-app`。

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make web-app
docker compose --profile demo up -d --build
```

启动后访问：

- [网页工作台](http://localhost:8080/app/)：浏览资讯、频道与简报。
- [API 文档](http://localhost:8080/docs)：查看和测试 REST API。
- [健康检查](http://localhost:8080/api/health)：查看运行模式与数据状态。

默认 `DEMO_MODE=1`，使用合成演示资讯，无需模型或飞书凭证。后台 worker 启动后生成首份简报，随后按计划更新；首次打开暂无数据时，可稍后刷新。

> Compose 的 `demo` / `full` profile 不会自动改变数据模式；是否采集真实内容由 `.env` 中的 `DEMO_MODE` 决定。MySQL 和应用数据通过 Docker volumes 持久化。

### 本地运行

需要 Python 3.11+、[uv](https://docs.astral.sh/uv/getting-started/installation/)、Make，以及 Node.js 22.12+ 和 npm。Makefile 默认选择 Python 3.13。

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make dev
make web-app
make run
make api
```

打开 [http://localhost:8080/app/](http://localhost:8080/app/)。使用其他 Python 版本时，将 `make dev` 改为 `make dev PY=python3.11`。

`make run` 执行一轮处理并更新简报与网页数据。本地持续定时运行时，在另一个终端执行：

```bash
.venv/bin/python -m app.worker --loop
```

## 配置真实信源与 AI 分析

### 从演示切换到真实采集

演示数据不会因关闭演示模式而自动清除。本地试用后，建议使用新的数据库文件开始真实采集，在 `.env` 中设置：

```dotenv
DEMO_MODE=0
DB_URL=sqlite:///data/discovery-live.db
ADMIN_TOKEN=replace-with-a-long-random-token
SOURCES_FILE=seeds/sources.demo.json
CHANNELS_FILE=seeds/channels.demo.json
```

这里的信源文件包含真实来源配置；合成资讯由独立的数据文件提供。检查并调整信源配置后，加载信源和频道，跳过合成资讯：

```bash
.venv/bin/python -m app.cli seed --no-signals
make run
make api
```

切换配置前先停止旧的 API / worker，修改后重新启动。Docker 的 `DB_URL` 由 Compose 指向 MySQL，以上 SQLite 路径只适用于本地运行；Docker 真实采集应从独立、空的 MySQL 数据库开始，设置 `DEMO_MODE=0` 后部署。

### 可选配置

| 用途 | 环境变量 |
| --- | --- |
| 模型分析与评分 | `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` |
| 飞书群推送 | `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_CHAT_ID` |
| Webhook 推送 | `WEBHOOK_URL` |
| 邮件推送 | `SMTP_HOST`、`SMTP_PORT`、`SMTP_FROM`、`SMTP_TO`，以及服务所需的认证配置 |
| 调度时间 | `TZ`、`DAILY_CRON` |

模型配置使用兼容 OpenAI 的接口，也可在工作台设置页保存。未配置模型时，系统使用本地规则与演示评分，可体验完整流程；这些分数不代表模型评估结果。

默认调度为 `Asia/Shanghai` 时区每天 `08:00`，周报在周一的管线运行中生成。也可以手动生成周报：

```bash
.venv/bin/python -m app.cli run --weekly
```

完整变量见 [.env.example](.env.example)，飞书配置见 [推送文档](docs/feishu.md)。执行 `make doctor` 可检查环境，`make health` 可查看采集异常。

<a id="api-mcp"></a>
## 连接 AI 助手与自动化工作流

### REST API

按主题、频道、地区、实体和时间筛选资讯，或直接获取最近的简报：

```bash
curl 'http://localhost:8080/api/signals?entity=openai&since=7d&limit=20'
curl 'http://localhost:8080/api/stats?group_by=region'
curl 'http://localhost:8080/api/briefs/latest?kind=daily'
```

完整参数与响应结构见运行实例的 [OpenAPI 文档](http://localhost:8080/docs)。

### MCP

支持 stdio 的 MCP 客户端可使用以下配置。将 `/absolute/path/to/discovery-one` 替换为本机仓库的绝对路径；先完成本地安装与数据初始化，并让 `DB_URL` 指向希望查询的数据库。

```json
{
  "mcpServers": {
    "discovery-one": {
      "command": "/absolute/path/to/discovery-one/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": {
        "DISCOVERY_ROOT": "/absolute/path/to/discovery-one",
        "DB_URL": "sqlite:////absolute/path/to/discovery-one/data/discovery.db"
      }
    }
  }
}
```

| 查询对象 | MCP 工具 |
| --- | --- |
| 资讯与统计 | `search_signals`、`get_signal`、`stats` |
| 频道与信源 | `list_channels`、`get_channel`、`list_sources` |
| 日报与周报 | `get_brief`、`list_briefs` |
| 实体动态 | `list_entities`、`get_tracked_entity` |

连接后，可以让 AI 助手“整理过去七天 OpenAI 的相关动态，并附上来源链接”或“读取最新周报，列出值得深入阅读的论文”。结果取决于实例已经采集的数据。

MCP 工具为只读，返回标题、短摘要、来源链接和元数据。仓库另有 `POST /mcp` 的单请求 JSON-RPC 入口；它与完整的 MCP Streamable HTTP 传输并不等同，客户端接入优先使用上述 stdio 配置。

## 当前版本说明

- **数据看板**：模型榜单、开源趋势、融资和产品数据目前为示例内容；切换真实采集模式不会将这些看板变为实时数据。
- **平台支持**：支持公开 feed、接口与适配的列表页；不包含所有社交平台的开箱即用采集，也不提供登录内容或付费墙绕过。
- **工作台配置**：部分信源与频道编辑以浏览器本地草稿保存，需要导出并应用配置；静态演示不能执行后台采集或持久化服务端设置。
- **访问控制**：管理写接口使用 Bearer token。本地演示在自动 token 模式下对回环访问放行；外部部署应显式设置 `ADMIN_TOKEN`。读取 API 默认开放，私有部署应在入口增加访问控制，并替换 Compose 默认数据库密码。
- **使用范围**：公开版本以自托管工作台为核心，尚不提供完整的多用户账号、评论与协作系统。

<a id="documentation"></a>
## 文档与开发

| 文档 | 内容 |
| --- | --- |
| [信源配置](docs/sources.md) | 采集器类型、字段、权限与配置示例 |
| [信源接入](docs/onboarding-agent.md) | URL 探测、试采与保存 |
| [频道规则](docs/channels.md) | 专属源、共享池、地区与排除规则 |
| [论文与 X](docs/paper-and-x.md) | 论文筛选与 X API 接入 |
| [飞书推送](docs/feishu.md) | 应用配置与推送接入 |
| [系统架构](docs/architecture.md) | 后端模块、数据处理与存储 |
| [安全说明](SECURITY.md) | 安全问题报告方式 |

主要技术栈：Python / FastAPI、React / TypeScript / Vite、SQLite / MySQL、Docker Compose。

欢迎通过 [Issues](https://github.com/bruceyan1028/discovery-one/issues) 反馈问题与建议，或提交 Pull Request 改进采集器、界面与文档。修改后端代码后，可运行：

```bash
make test
make lint
```

代码采用 [MIT License](LICENSE)，项目名称、Logo 与品牌资产的使用说明见 [NOTICE](NOTICE)。第三方内容与信源遵循各自的许可和服务条款。
