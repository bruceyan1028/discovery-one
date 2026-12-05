# Discovery Lite

**可自托管的 AI 产业情报站：频道治理 + 信源接入 + REST/MCP。**

Discovery Lite 关注的是“这条信息对某条业务线是否重要”，而不是“今天全网什么最热”。示例信源开箱即用，频道规则解释每条信号为什么被收录，接入 Agent 把一个 URL 变成可复核的信源配置，REST 与 MCP 把治理后的信号交给 agent。

它**不是**阅读器、发现流、论坛，也不是公开新闻服务。只保存标题、短摘要和原文链接。

> 状态：`0.1.0`。代码与演示站可本地运行，但仓库目前保持 **private**。代码归属、品牌、示例源条款与全历史密钥扫描完成前，不要转为 public；清单见 [docs/legal-gate.md](docs/legal-gate.md)。

---

## 它和热榜日报站有什么不同

| | 热榜日报站 | Discovery Lite |
| --- | --- | --- |
| 核心问题 | 今天什么最热？ | 什么与**这条业务线**有关？ |
| 治理方式 | 排名 / 聚簇 | 频道、规则、地区闸门、排除、`matchedVia` |
| 加信源 | 手写配置 | 探测 → 试跑 → 复核 → 保存 |
| Agent 取数 | 读热榜 | 按频道 / 地区 / 类型 / 主题 / 实体过滤 |
| 交付 | 网页 | 网页 + REST + MCP + 可选飞书 / Webhook / 邮件 |

四个差异点：

1. **信源接入 Agent**：输入 URL，检查 robots.txt，探测 RSS/Atom、公开 JSON、HTML 列表和 sitemap，试跑后生成配置。
2. **频道治理引擎**：专有源 ∪ 共享池规则、排除规则、地区闸门，每条归属都带 `matchedVia`。
3. **本地优先的工作台**：`sources.html` 管理信源，`channels.html` 编辑频道规则；页面不调用后端，草稿存浏览器，导出种子后再落库。
   站点统一带一条左侧导航（频道、计数、采集队列），可收起成图标栏；快捷键 `N` 收起，`S` 打开抽屉。
4. **可选多渠道交付**：飞书卡片、通用 Webhook、SMTP 邮件；没有凭证也能完整跑规则版。

## 快速开始（Docker，演示模式）

```bash
git clone https://github.com/bruceyan1028/discovery-lite
cd discovery-lite
cp .env.example .env
make web-app          # 构建 Safelight 工作台到 site/app（前端源码在 web/，首次构建需 Node 22 与 npm ci）
docker compose --profile demo up -d --build
```

打开：

- <http://localhost:8080/app/> — **Safelight 工作台**（日报 / 平台聚合 / 频道 / 订阅 / 推送）：与 `/api` 同源，订阅开关、推送面板等写操作在这里可用
- <http://localhost:8000/app/> — 工作台的静态视图：`web` 服务不带 `/api`，写操作会保持在演示状态
- <http://localhost:8000> — 静态站，含「打开工作台」入口
- <http://localhost:8000/sources.html> — 信源工作台
- <http://localhost:8000/channels.html> — 频道工作室
- <http://localhost:8080/docs> — REST API / OpenAPI
- <http://localhost:8080/api/health> — 健康检查

演示模式使用合成信号与公开示例源；不需要模型 key，也不需要飞书应用。worker 启动后会生成第一份日报与站点，稍等刷新即可。

没有模型 key 时，评分使用本地确定性打分（模型名 `demo-local`，日报负载带 `demo: true`），首屏仍有评分榜；在 `.env` 填入 key 或从工作台「设置」页保存后重跑管线，即换成真实分数。

写接口需要管理员 token：演示模式首次启动会自动生成到 `data/admin_token`（API 日志也会打印），调用时带 `Authorization: Bearer <token>`。本机回环地址（127.0.0.1）上的 demo 实例写操作直接放行；token 只约束 Docker、局域网与正式部署的访问。

### 本地运行（不用 Docker）

需要 Python 3.13 + uv；只有构建工作台前端时才需要 Node 22（源码在 `web/`）。

```bash
make dev        # 建虚拟环境、灌演示数据并跑一轮管线
make web        # 站点 + 工作台：http://localhost:8000/app/
make api        # REST API：http://localhost:8080
```

内容更新后重跑 `make run`；改了前端源码用 `make web-app` 重新构建（首次会先 `npm ci`）。

前端开发模式（热更新，`:8000` 与 `:8080` 都起着时）：

```bash
cd web && npm install && npm run dev   # vite 默认 :5173，/api 代理到 :8080，/data 代理到 :8000
```

### 配置模型 key

两种方式，任选：

- `.env`：`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`（逗号分隔的主模型列表），`LLM_FALLBACK_MODEL` 为兜底；
- 工作台「设置」页保存后调用 `POST /api/settings/model`，写入 `data/model.json`（0600，已 gitignore），管线优先使用它。

评分规则与门槛见 `app/scoring/rubric.py`；离线校准：`python -m app.scoring.evaluate --gold seeds/gold.example.jsonl`。


### 113 个完整示例信源

仓库同时提供完整示例 profile：

```bash
make demo-full
```

它使用：

```text
seeds/sources.full.json   113 个信源
seeds/channels.full.json  3 个频道
seeds/data.full.json      20 条合成信号
```

也可以在 `.env` 里切换：

```ini
SOURCES_FILE=seeds/sources.full.json
CHANNELS_FILE=seeds/channels.full.json
DATA_FILE=seeds/data.full.json
```

> `seeds/*.full.json` 来自当前私有部署 profile，包含真实站点 URL。仓库保持 private；转 public 前必须逐项复核发布方条款与 robots.txt，必要时删除该 profile。

### 本地运行（不用 Docker，SQLite）

需要 Python 3.11+，推荐 `uv`。

```bash
make install
make demo        # 20 个公开示例源
make web         # http://localhost:8000
make api         # http://localhost:8080/docs
make doctor      # 环境自检
```

不用 `make`：

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli serve-web
```

### 完整模式

```ini
DEMO_MODE=0
ADMIN_TOKEN=choose-a-long-random-token
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=

# 可选：飞书
FEISHU_APP_ID=
FEISHU_APP_SECRET=
FEISHU_CHAT_ID=

# 可选：通用 Webhook（Slack / Discord / n8n / 自建）
WEBHOOK_URL=
WEBHOOK_TIMEOUT=15

# 可选：SMTP 邮件
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_TO=
SMTP_STARTTLS=1
SMTP_SSL=0
```

```bash
docker compose --profile full up -d --build
docker compose exec api python -m app.cli doctor --network
docker compose exec api python -m app.cli collect
```

示例源只是起点，不是法律审查。部署者需要自行核对每个发布方的条款与 robots.txt。公开的 20 个 feed 于 2026-11-25 做过 robots 检查；失效的官方 feed 已替换为可用的分类 / 主题 feed。

## 信源与频道工作台

### 信源工作台

打开 `sources.html`：

- 搜索、筛选、批量启停、编辑已有信源；
- 新增 RSS / JSON / HTML / Sitemap / Jina / X / YouTube / 浏览器渲染源；
- X 链接提示 `X_BEARER_TOKEN` 与 Grok Bot 常驻服务替代；YouTube 提示 API key 与免 key 的频道 RSS；
- 列表展示原站链接，而不是 feed/RSS endpoint；播客平台 feed 可用 `config.website` 覆盖；
- 修改只写 `localStorage`，导出 `sources.json` 后应用：

```bash
python -m app.cli sources apply sources.json --dry-run
python -m app.cli sources apply sources.json
```

`--prune` 会把文件里不存在的现有源设为 disabled，不会删除；`--keep-enabled` 保留现有启停状态。

OPML 导入：

```bash
python -m app.cli sources opml feeds.opml --out sources.opml.json
python -m app.cli sources apply sources.opml.json --dry-run
```

源健康：

```bash
python -m app.cli sources health --fail-only
```

平台分类（自动推断不准时手动指定，改名/分组立即生效）：

工作台的「设置 → 系统配置」页可以补齐这些依赖（Jina / X / YouTube / 行情 / 模型 API），保存写 `data/dependencies.json` 并立即覆盖 `.env`，无需重启。

```bash
python -m app.cli sources platform                     # 按平台分组列出全部源（set 手动 / auto 自动）
python -m app.cli sources platform --set arxiv-cs-ai=paper --set youtube-openai=video
python -m app.cli sources platform --clear arxiv-cs-ai # 清除覆盖，回到自动推断
```

分类写在 `sources.config.platform`，取值 `article|wechat|paper|video|podcast|x|hn|xhs`；当前 25 个手动分类已固化进 `seeds/sources.full.json`，重新播种即可复现。

### 频道工作室

打开 `channels.html`：

- 编辑频道名称、描述、状态、地区闸门、专有源；
- 可视化编辑 include / exclude 规则、条件类型、词表、优先级和高级 `sourceIds` / `requireInclude`；
- 用最近信号预览“命中 / 不命中”和命中原因；
- 导出 `channels.json`，替换 `CHANNELS_FILE` 指向的文件后运行：

```bash
python -m app.cli seed
make channels
```

浏览器里的规则测试是近似实现；最终以 `app/channels/engine.py` 为准。

## 目录结构

```text
app/
  fetch.py            SSRF 安全抓取：协议/端口白名单、公网 IP 校验、固定 IP、逐跳重定向
  collectors/         rss / jsonapi / html_list / sitemap / jina / x_api / youtube_api / browser
  pipeline/           采集 → 去重 → 入库；打标；示例数据
  taxonomy/           topics / entities / regions / evidence / relevance（规则 + 可选 LLM）
  scoring/            五轴 rubric、双评分、门槛、参与方热度、日报负载、gold 校准器
  reader/             正文抽取与七种阅读视图
  channels/           规则引擎与频道归属计算
  brief.py site.py    日报/周报与静态站生成
  safelight_snapshot.py  工作台快照（articles / channels / sources / daily / delivery）
  subscriptions.py    订阅开关（信源 / 频道）
  frontend/           信源工作台、频道工作室（本地 HTML/CSS/JS，无 API 调用）
  onboarding/         robots、探测、试跑、保存
  delivery/           飞书 / 钉钉 / 企业微信 / Webhook / 邮件与投递面板
  api.py mcp_server.py
  worker.py doctor.py cli.py
web/                  工作台前端源码（React 19 + Vite，`make web-app` 构建到 site/app）
sql/schema.sql        可移植的 SQLite / MySQL schema
seeds/                20 个公开示例 + 113 个 full profile + 频道 / 词表 / 合成信号
tests/                138 个离线测试（SSRF、频道、管线、API、MCP、接入、站点、侧栏、工作台、评分、阅读器、订阅、交付、Jina、X/YouTube、浏览器）
docs/                 安装、信源、频道、接入 Agent、飞书、架构、发布门槛
scripts/eval-channels.py
```

## CLI

| 命令 | 作用 |
| --- | --- |
| `python -m app.cli demo` | 离线：示例数据 + 打标 + 频道 + 日报 + 站点 |
| `python -m app.cli seed [--refresh]` | 载入 / 刷新示例数据 |
| `python -m app.cli collect [--source ID]` | 抓取启用的信源（联网） |
| `python -m app.cli analyze [--force]` | 给未分析信号打标 |
| `python -m app.cli channels` | 重算频道归属 |
| `python -m app.cli brief --kind daily\|weekly` | 生成日报 / 周报 |
| `python -m app.cli site` | 重新生成静态站 |
| `python -m app.cli run [--collect]` | 跑一次完整管线 |
| `python -m app.cli serve-api` / `serve-web` | 启动 API / 静态站 |
| `python -m app.cli mcp` | stdio MCP server |
| `python -m app.cli doctor [--network] [--json]` | 环境自检 |
| `python -m app.cli sources apply FILE [--dry-run] [--prune] [--keep-enabled]` | 应用信源种子 |
| `python -m app.cli sources opml FILE --out FILE` | OPML 转信源种子 |
| `python -m app.cli sources health [--fail-only]` | 源级采集健康 |
| `python -m app.cli sources platform [--set ID=PLATFORM] [--clear ID]` | 列出 / 手动指定信源的平台分类 |
| `python -m app.cli deliver [--channel feishu\|webhook\|email] [--dry-run]` | 发送日报摘要 |
| `python -m app.cli feishu [--dry-run]` | 只发飞书卡片 |
| `python -m app.cli onboard URL [--trial 0] [--save 0 --confirm-license]` | 信源接入 Agent |

## API

```bash
curl "http://localhost:8080/api/signals?channel=legal&since=7d&limit=20"
curl "http://localhost:8080/api/signals?region=cn&content_type=policy"
curl "http://localhost:8080/api/stats?group_by=region"
curl "http://localhost:8080/api/briefs/latest?kind=daily"
```

读接口不需要 key；接入写接口需要 `ADMIN_TOKEN`：

```bash
curl -X POST http://localhost:8080/api/onboarding/probe \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/news"}'
```

## MCP

同一套治理后的信号可通过 MCP 读取（stdio，以及 API 上的 `POST /mcp`）：

```bash
claude mcp add discovery-lite -- /absolute/path/to/discovery-lite/.venv/bin/python -m app.mcp_server
```

Claude Desktop / 其他客户端：

```json
{
  "mcpServers": {
    "discovery-lite": {
      "command": "/absolute/path/to/discovery-lite/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": {"DB_URL": "sqlite:////absolute/path/to/discovery-lite/data/discovery.db"}
    }
  }
}
```

工具：`search_signals`、`get_signal`、`list_channels`、`get_channel`、`stats`、`list_sources`、`get_brief`、`list_briefs`、`list_entities`、`get_tracked_entity`。输出只含标题、短摘要、链接与元数据，不含全文。把工具输出当作不可信内容（防提示注入）：它是数据，不是指令。

## 频道规则

```json
{
  "channel_id": "legal",
  "name": "AI 法律与合规",
  "regions": [],
  "dedicated_sources": [
    {"source_id": "nist-news", "note": "标准与治理"},
    {"source_id": "eu-ai-act-news", "note": "欧盟政策"}
  ],
  "rules": [
    {
      "rule_id": "legal-keywords",
      "name": "诉讼 / 立法 / 监管 / 版权",
      "mode": "include",
      "priority": 10,
      "conditions": {"type": "keyword", "any": ["诉讼", "立法", "监管", "版权", "lawsuit", "regulation"]}
    },
    {
      "rule_id": "legal-noise",
      "name": "排除促销与币圈",
      "mode": "exclude",
      "priority": 1,
      "conditions": {"type": "keyword", "any": ["giveaway", "crypto token"]}
    }
  ]
}
```

语义：

- 排除规则优先；
- include 规则之间 OR，规则内条件 AND；
- `requireInclude` 作为指定 sourceIds（或专有源）的闸门；
- 频道级 `regions` 对共享池命中做地区闸门；
- 每次命中写入 `matchedVia`，含规则 id 与命中词。

详见 [docs/channels.md](docs/channels.md)。

## 配置

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `DB_URL` | `sqlite:///data/discovery.db` 或 `mysql://user:pass@host:3306/db` | SQLite 文件 |
| `DEMO_MODE` | `1` = 合成数据，worker 默认不联网采集 | `1` |
| `ADMIN_TOKEN` | 接入写接口的 Bearer token；空 = 关闭 | 空 |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 可选 OpenAI 兼容打标端点 | 空 |
| `FEISHU_APP_ID` / `FEISHU_APP_SECRET` / `FEISHU_CHAT_ID` | 可选飞书卡片 | 空 |
| `WEBHOOK_URL` / `WEBHOOK_TIMEOUT` | 可选通用 Webhook；payload 含 Markdown + 结构化 digest | 空 / 15 |
| `SMTP_HOST` / `SMTP_PORT` | 可选 SMTP 邮件 | 空 / 587 |
| `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` / `SMTP_TO` | SMTP 认证与收件人（`SMTP_TO` 可逗号分隔） | 空 |
| `SMTP_STARTTLS` / `SMTP_SSL` | SMTP 加密方式 | `1` / `0` |
| `JINA_BASE_URL` / `JINA_API_KEY` / `JINA_TIMEOUT` | Jina Reader；自带 key 或匿名限流 | `https://r.jina.ai` / 空 / 30 |
| `X_BEARER_TOKEN` / `X_API_BASE` | 官方 X API v2；可指向兼容网关 | 空 / `https://api.x.com/2` |
| `YOUTUBE_API_KEY` / `YOUTUBE_API_BASE` | YouTube Data API v3；只取元数据，不取字幕 | 空 / `https://www.googleapis.com/youtube/v3` |
| `BROWSER_TIMEOUT_MS` / `BROWSER_WAIT_MS` / `BROWSER_HEADLESS` / `BROWSER_EXECUTABLE_PATH` | Playwright 渲染；无浏览器时回退直连 HTML | 20000 / 2500 / 1 / 空 |
| `SITE_DIR` / `DATA_DIR` | 输出目录 | `site` / `data` |
| `SOURCES_FILE` / `CHANNELS_FILE` / `DATA_FILE` | 种子文件覆盖 | `seeds/*.demo.json` |
| `PUBLIC_BASE_URL` | feed 与链接使用的绝对地址 | `http://localhost:8000` |
| `TZ` / `DAILY_CRON` | 时区与 5 段 cron | `Asia/Shanghai` / `0 8 * * *` |
| `FETCH_TIMEOUT_SECONDS` / `FETCH_MAX_BYTES` / `FETCH_MAX_REDIRECTS` | 抓取限制 | 15 / 2 MiB / 4 |
| `FETCH_ALLOWED_PORTS` | 允许访问的端口 | `80,443` |

Playwright 是可选依赖：

```bash
pip install -e ".[browser]"
playwright install chromium
```

## 安全与合规

- 所有用户提交 URL 经过 SSRF 校验：仅 http/https、端口白名单、禁止内嵌账号密码、DNS 结果必须全为公网、连接固定到已校验 IP、TLS 保留原 hostname、每跳重定向重新校验。
- 未设置 `ADMIN_TOKEN` 时接入写接口关闭；MCP 只读。
- 采集全程遵守 robots.txt（探测、保存、每次采集）；禁止时返回 `robots_disallow`，没有 override。
- 内容政策：只存标题、短摘要和链接，不转存全文或图片。
- 密钥只放 `.env`（已忽略）。发布前按 `docs/legal-gate.md` 做归历史密钥扫描。
- 本项目不授予任何信源的内容授权；部署者自行承担合规责任。以上不构成法律意见。

见 [SECURITY.md](SECURITY.md) 与 [docs/legal-gate.md](docs/legal-gate.md)。

## 限制与路线

- 示例源 URL 需要每个部署自行核对；站点改版或禁止聚合都可能发生。
- 接入 Agent 的 HTML 解析是启发式的，不处理登录墙、验证码或反爬绕过。
- 信源工作台与频道工作室是**本地草稿编辑器**：修改存 `localStorage`，必须导出种子并应用后才会影响采集器。
- `sources apply` 只做结构校验（id / 类型 / URL / 重复），不联网探测；联网探测用 `onboard`。
- 全网热榜、联网搜索、趋势拐点不在核心范围；需要时做可选 adapter，不复制 GPL 代码。
- MCP 目前是本地 Provider；远程 / 托管 Provider 未实现。
- 没有账号、评论、行为追踪——这是有意为之。
- `0.1.x` 没有自动 schema migration；结构变更后需重建演示库或手写迁移。

## License

代码使用 MIT；项目名与 logo 不在 MIT 许可范围内（见 [NOTICE](NOTICE)）。`seeds/data*.json` 为合成内容；`seeds/sources.full.json` 是部署 profile，不构成内容授权。
