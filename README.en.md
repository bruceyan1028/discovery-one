# Discovery One · AI News Aggregator & Industry Intelligence

**Follow the AI industry in one place. Bring sources together, spot important changes, and track what matters to you.**

[中文](README.md) | English

[![Discovery One](.github/assets/readme-cover-v10-en.png)](https://bruceyan1028.github.io/discovery-one/)

[![Live Demo](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E6%BC%94%E7%A4%BA-Live_Demo-2EA44F?style=for-the-badge&logo=githubpages&logoColor=white)](https://bruceyan1028.github.io/discovery-one/)

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Self Hosted](https://img.shields.io/badge/Self--Hosted-Docker-2496ED?logo=docker&logoColor=white)](#quick-start)
[![MCP](https://img.shields.io/badge/Agent_Access-MCP_%2B_REST-111827)](#api-mcp)

Discovery One is a **self-hosted AI news aggregator and industry intelligence platform** for people working in AI. Bring news, technical blogs, research papers, open-source updates, social posts, videos, and podcasts into one workspace. Use AI-assisted filtering, classification, and scoring to produce daily and weekly briefings, then explore updates by topic, organization, and entity.

Customize your channels and sources, receive briefings through **Feishu, webhooks, or email**, and connect your AI assistants and automation workflows through **MCP / REST API**.

**[Static demo](https://bruceyan1028.github.io/discovery-one/) · [Quick start](#quick-start) · [Add sources](#sources) · [Connect an AI assistant](#api-mcp) · [Documentation](#documentation)**

> The static demo shows the interface and mirrored content. Live collection, background jobs, and server settings require your own deployment. Data dashboards serve packaged real snapshots and can connect to an optional `BOARD_API_BASE` production upstream, falling back to the packaged snapshots per board.

## What you can do

| Capability | What it helps you do |
| --- | --- |
| **Aggregate multiple platforms** | Browse public news, blogs, papers, open-source projects, and social updates in one place. Connect video and podcast entries through supported APIs or feeds. |
| **AI daily and weekly briefings** | Classify, filter, and score collected items, then generate briefings with links to the original sources. Model integration is optional. |
| **Custom topic channels** | Organize sources with topic, region, and exclusion rules to follow a research area, product category, or business line. |
| **Organization and entity tracking** | Query updates by entity and time through the API or MCP, and retrieve recent information about recognized entities. |
| **Data dashboards** | Browse model, repository, funding, and product views. The backend hosts real snapshots and image assets, supports a production upstream, and falls back per board when that upstream fails. |
| **Custom sources** | Probe a URL, test a candidate source, and save its configuration. Import existing RSS subscriptions through OPML. |
| **Scheduled delivery** | Send briefings to Feishu, a generic webhook, or an SMTP mailbox. |
| **Self-hosting and open interfaces** | Run locally with SQLite or deploy Docker + MySQL. Query items, channels, briefings, and entities through REST and read-only MCP tools. |

Use it to follow research and open-source projects, keep product teams informed about model and application updates, or organize industry and company information for strategy, investment, and business research.

## From sources to briefings

```mermaid
flowchart LR
    A[Public sources across platforms] --> B[Collect and deduplicate]
    B --> C[Classify, filter, and score]
    C --> D[Topic channels and entity search]
    D --> E[Daily and weekly briefings]
    E --> F[Web workspace]
    E --> G[Feishu / Webhooks / Email]
    D --> H[MCP / REST API]
```

Items retain their source and original link. Channel membership also includes a reason, helping you refine the rules that shape future briefings.

<a id="sources"></a>
## Supported sources

Platform coverage depends on available public APIs, feeds, and page structures. The current collectors support:

| Connection | Typical content | Requirements |
| --- | --- | --- |
| RSS / Atom | News, technical blogs, paper updates, podcast entries | An accessible feed URL |
| JSON API | Repositories, community feeds, other structured lists | Endpoint and field mappings |
| HTML lists / Sitemaps | Newsrooms, release notes, article lists | List selectors or URL filters |
| Official X API | Public account updates | `X_BEARER_TOKEN` |
| YouTube Data API | Video titles, descriptions, and links | `YOUTUBE_API_KEY` and a channel ID |
| Jina Reader / Playwright (optional) | Public lists that require rendering | Service configuration or browser dependencies |

Video and podcast support focuses on entry metadata; media downloads and automatic transcription are not included. Availability depends on API permissions and trial results. See [source configuration](docs/sources.md) and [papers and X](docs/paper-and-x.md).

<details>
<summary><strong>Add your own sources and RSS subscriptions</strong></summary>

After installing locally, run this from the repository root:

```bash
.venv/bin/python -m app.cli onboard https://example.com/news
```

Replace the example URL with your target website. Review the candidates, then test the selected candidate, for example index `0`:

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --trial 0
```

After reviewing the source terms and trial output, save and enable it:

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --save 0 --confirm-license --enable
```

To import an existing OPML subscription list:

```bash
.venv/bin/python -m app.cli sources opml feeds.opml --out sources.opml.json
.venv/bin/python -m app.cli sources apply sources.opml.json --dry-run
.venv/bin/python -m app.cli sources apply sources.opml.json
```

See [source onboarding](docs/onboarding-agent.md) and [channel rules](docs/channels.md).

</details>

<a id="quick-start"></a>
## Quick start

### Deploy with Docker

Requirements: Git, Docker Compose v2, Make, and **Node.js 22.12+ with npm**. The Docker image uses a prebuilt frontend, so run `make web-app` before building the image.

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make web-app
docker compose --profile demo up -d --build
```

Open:

- [Web workspace](http://localhost:8080/app/): browse items, channels, and briefings.
- [API documentation](http://localhost:8080/docs): explore and test the REST API.
- [Health check](http://localhost:8080/api/health): inspect the mode and data status.

The default `DEMO_MODE=1` uses synthetic news items and requires no model or Feishu credentials. The worker generates the first briefing on startup and then updates on schedule. Refresh the workspace after the initial run if it is still empty.

> The Compose `demo` / `full` profile does not set the data mode. `DEMO_MODE` in `.env` determines whether the pipeline collects real content. MySQL and application data are persisted in Docker volumes.

### Run locally

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/getting-started/installation/), Make, and Node.js 22.12+ with npm. The Makefile selects Python 3.13 by default.

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make dev
make web-app
make run
make api
```

Open [http://localhost:8080/app/](http://localhost:8080/app/). To select another Python version, replace `make dev` with `make dev PY=python3.11`.

`make run` processes one cycle and refreshes briefings and workspace data. To keep a scheduled worker running locally, open another terminal and run:

```bash
.venv/bin/python -m app.worker --loop
```

## Configure live sources and AI analysis

### Switch from demo to live collection

Turning off demo mode does not remove existing synthetic items. After a local trial, use a new database file for live collection. Set the following in `.env`:

```dotenv
DEMO_MODE=0
DB_URL=sqlite:///data/discovery-live.db
ADMIN_TOKEN=replace-with-a-long-random-token
SOURCES_FILE=seeds/sources.demo.json
CHANNELS_FILE=seeds/channels.demo.json
```

The source file contains real source configurations; synthetic items come from a separate data file. Review and adjust the sources, then load sources and channels without synthetic items:

```bash
.venv/bin/python -m app.cli seed --no-signals
make run
make api
```

Stop the previous API and worker before switching configuration, then restart them. Compose overrides `DB_URL` with a MySQL connection, so the SQLite path above applies only to local execution. For live collection in Docker, start with a separate empty MySQL database and deploy with `DEMO_MODE=0`.

### Optional integrations

| Purpose | Environment variables |
| --- | --- |
| Model analysis and scoring | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` |
| Feishu delivery | `FEISHU_APP_ID`, `FEISHU_APP_SECRET`, `FEISHU_CHAT_ID` |
| Webhook delivery | `WEBHOOK_URL` |
| Email delivery | `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_TO`, and any required authentication settings |
| Schedule | `TZ`, `DAILY_CRON` |

Model integration uses an OpenAI-compatible API. You can also save model settings from the workspace. Without a configured model, local rules and demo scores keep the workflow usable; these scores are not model evaluation results.

The default schedule is daily at `08:00` in `Asia/Shanghai`. Weekly briefings are generated during Monday's pipeline run. To generate one manually:

```bash
.venv/bin/python -m app.cli run --weekly
```

See [.env.example](.env.example) for configuration variables and [Feishu setup](docs/feishu.md) for delivery instructions. Run `make doctor` to check the environment and `make health` to inspect collection failures.

<a id="api-mcp"></a>
## Connect AI assistants and workflows

### AI chat and Copilot

Choose **AI 对话** in the workbench navigation to open the full page (append `#/ai` to the workbench URL), or open **Copilot** in the lower-right corner to ask questions while reading. Select text before opening Copilot to quote it, or use `@` to add sources. Both views share your draft, streaming answer, and conversation history saved in this browser.

- **With the API**, configure a streaming Chat Completions model and use the workbench’s existing admin access. Deep research searches the local collection, checks citations, and shows the steps it ran. Choose **只问这条** on a source from the latest answer to restrict a follow-up to that record. Regular chat can use read-only tools to look up briefings and statistics.
- **On GitHub Pages and static mirrors**, both views offer **本地检索** (local search). The browser matches titles, sources, and summaries in the loaded snapshot and displays up to four excerpts. Queries stay in the browser. Local search uses no model or LangSmith tracing and keeps its history separate from API conversations. The official Pages site also supports [temporary pairing with a signed-in Dev account](docs/research-harness.md) for model-backed answers.

See the [research harness setup, citation scope, and tracing guide](docs/research-harness.md) (Chinese).

### REST API

Filter items by topic, channel, region, entity, and time, or retrieve the latest briefing:

```bash
curl 'http://localhost:8080/api/signals?entity=openai&since=7d&limit=20'
curl 'http://localhost:8080/api/stats?group_by=region'
curl 'http://localhost:8080/api/briefs/latest?kind=daily'
```

See your instance's [OpenAPI documentation](http://localhost:8080/docs) for parameters and response schemas.

### MCP

For an MCP client with stdio support, use the configuration below. Replace `/absolute/path/to/discovery-one` with the absolute path to your local checkout. Complete local installation and data initialization first, and point `DB_URL` to the database you want to query.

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

| Data | MCP tools |
| --- | --- |
| Items and statistics | `search_signals`, `get_signal`, `stats` |
| Channels and sources | `list_channels`, `get_channel`, `list_sources` |
| Daily and weekly briefings | `get_brief`, `list_briefs` |
| Entity updates | `list_entities`, `get_tracked_entity` |

Once connected, ask your assistant to “summarize OpenAI updates from the past seven days with source links” or “read the latest weekly briefing and identify papers worth a closer look.” Results depend on the data your instance has collected.

MCP tools are read-only and return titles, short summaries, source links, and metadata. The repository also exposes single-request JSON-RPC at `POST /mcp`; this is not a full MCP Streamable HTTP transport. Use the stdio configuration above for client integration.

## Current version notes

- **Dashboards:** Model rankings, repository trends, funding, and product data are served by `/api/boards/*`. Configure `BOARD_API_BASE` for a production upstream; the API retains the last good snapshot when an upstream board fails.
- **Platform coverage:** Collectors support public feeds, APIs, and compatible list pages. The project does not include ready-made collection for every social platform or bypass access restrictions and paywalls.
- **Workspace configuration:** Some source and channel edits remain browser-local drafts until exported and applied. The static demo cannot run collection jobs or persist server settings.
- **Access control:** Administrative writes use a Bearer token. Local demo instances allow loopback writes in automatic-token mode; set `ADMIN_TOKEN` explicitly for external deployments. Read APIs are open by default. Add access controls at the ingress for private deployments and replace Compose's default database passwords.
- **Scope:** The public version centers on a self-hosted workspace. It does not yet provide a complete multi-user account, commenting, or collaboration system.

<a id="documentation"></a>
## Documentation and development

The detailed guides below are currently in Chinese.

| Guide | Contents |
| --- | --- |
| [Sources](docs/sources.md) | Collector types, fields, permissions, and examples |
| [Source onboarding](docs/onboarding-agent.md) | URL probing, trial collection, and saving |
| [Channels](docs/channels.md) | Dedicated sources, shared pools, regions, and exclusions |
| [Papers and X](docs/paper-and-x.md) | Paper filtering and X API integration |
| [Feishu](docs/feishu.md) | Application configuration and delivery |
| [Architecture](docs/architecture.md) | Backend modules, processing, and storage |
| [Security](SECURITY.md) | Reporting security issues |

Built with Python / FastAPI, React / TypeScript / Vite, SQLite / MySQL, and Docker Compose.

Report problems and ideas through [Issues](https://github.com/bruceyan1028/discovery-one/issues), or submit a pull request to improve collectors, the interface, or documentation. For backend changes, run:

```bash
make test
make lint
```

Source code is licensed under the [MIT License](LICENSE). See [NOTICE](NOTICE) for terms covering the project name, logo, and brand assets. Third-party content and sources remain subject to their own licenses and terms.
