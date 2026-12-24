# 安装与部署

## 1. 环境要求

| 项 | 要求 |
| --- | --- |
| Python（本地运行） | 3.11+，推荐 3.13 |
| Docker（容器运行） | Docker 24+ / Docker Compose v2 |
| 磁盘 | 2 GB 以上（演示数据很小，日志与数据库会增长） |
| 端口 | 8080（API + 工作台）、3306（仅容器内 MySQL） |
| 网络 | 首次抓取需要出站 80/443；不透传任何代理 |

## 2. 配置

```bash
cp .env.example .env
```

最少需要关注三项：

```ini
DB_URL=sqlite:///data/discovery.db
DEMO_MODE=1
ADMIN_TOKEN=
```

- `DB_URL`：本地 SQLite 直接用默认值；容器模式由 `docker-compose.yml` 覆盖为 MySQL。
  绝对路径写成 `sqlite:////absolute/path.db`（四个斜杠）。
- `DEMO_MODE=1`：使用 `seeds/data.demo.json` 的合成信号；worker 默认不联网采集。
  正式部署改为 `0`。
- `ADMIN_TOKEN`：接入 Agent 的写接口开关。为空时 `/api/onboarding/*` 返回 403。
  生成方式：`python -c "import secrets;print(secrets.token_urlsafe(32))"`。

> `.env` 已在 `.gitignore` 中。不要把密钥提交进仓库；发布前按
> [legal-gate.md](legal-gate.md) 做全历史扫描。

## 3. Docker：demo 模式（约 5 分钟）

```bash
cp .env.example .env
docker compose --profile demo up -d --build
docker compose ps
```

启动顺序：MySQL 健康 → API 建表并载入演示数据 → worker 生成日报。

打开：

- 工作台：<http://localhost:8080/app/>
- API 文档：<http://localhost:8080/docs>
- 健康检查：<http://localhost:8080/api/health>

首次打开工作台如果看到占位数据，等 worker 跑完（一般 10–30 秒）后刷新。

## 4. Docker：完整模式（约 30 分钟）

```bash
# 1. .env 中设置 DEMO_MODE=0、ADMIN_TOKEN
# 2. 可选：填 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
# 3. 可选：填 FEISHU_APP_ID / FEISHU_APP_SECRET / FEISHU_CHAT_ID
# 4. 可选：填 WEBHOOK_URL，或 SMTP_HOST / SMTP_TO / SMTP_FROM

docker compose --profile full up -d --build
docker compose exec api python -m app.cli doctor --network
docker compose exec api python -m app.cli collect
```

`collect` 会抓取 `sources` 表中 `enabled=1` 的源。示例源只是候选，**逐个核对条款后再启用**。

## 5. 本地运行（SQLite）

推荐使用 `uv`：

```bash
make install      # 创建 .venv 并安装 [dev]
make demo         # 20 个公开示例源
make demo-full    # 113 个完整示例源
make web-app      # 构建工作台到 site/app
make api          # http://localhost:8080/app/
```

没有 `uv` 时：

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli serve-api
```

## 5.1 定时抓取（worker 常驻）

`app.worker --loop` 启动后先跑一轮完整管线，之后按 `.env` 的 `TZ` / `DAILY_CRON`
（默认 `Asia/Shanghai`、每天 08:00）等待下一轮。每轮结束都会写出
`site/data/discovery-one.json`，本地工作台刷新即可看到当日数据。

Docker 部署时 `worker` 服务已经自动常驻；非 Docker 部署需要自己托管进程：

- macOS（launchd）：把 [deploy/discovery-one-worker.plist.example](../deploy/discovery-one-worker.plist.example)
  里的路径替换成本机路径，拷到 `~/Library/LaunchAgents/` 后 `launchctl load`。
  注意电脑关机或深度睡眠期间不会执行，唤醒后会补跑一轮。
- Linux（systemd）：把 [deploy/discovery-one-worker.service](../deploy/discovery-one-worker.service)
  里的路径替换好，`systemctl enable --now discovery-one-worker`。

也可以只跑一次或手动补一轮：

```bash
make run       # 完整管线（含抓取，取决于 DEMO_MODE）
make export    # 不抓取，只按现有数据库重建工作台快照
```

## 5.2 两种部署形态

同一套代码支持两种互不影响的用法，先确定你要哪一种：

| | 公共展示站（维护者） | 用户自部署（开源使用者） |
| --- | --- | --- |
| 运行位置 | GitHub Actions + Pages | 用户自己的机器 / 服务器 |
| 数据来源 | dev 公开快照与独立采集 | 用户自己的 `data/discovery.db` |
| 密钥位置 | 仓库 Settings → Actions Secrets/Variables | 用户自己的 `.env`（已在 `.gitignore`） |
| 同步方式 | 每日同步、推送触发构建、手动发布 | `worker --loop` + `DAILY_CRON` |

### 公共展示站（维护者视角）

维护者使用 [pages-dev-snapshot.yml](../.github/workflows/pages-dev-snapshot.yml) 每天在北京时间 11:17 同步 dev 公开页面、看板和频道归档。定时任务最多等待两小时，确认当天的日报已进入公开快照。手动运行可立即同步当前版本。运行机器需在线并能访问 dev。

发布前会核对文章总数、频道条目和日报引用。首屏包含各频道最新几篇文章，其余内容按平台分批加载。同步失败时保留已发布的页面。

维护者的同步任务在运行机器的 `~/.cache/discovery-one/pages/reader-views-v1.json` 中暂存当前公开文章的有效正文。文章 ID、平台、链接、标题和发布时间都一致时，才会复用已核对的正文。最近 72 小时的文章、热门条目和日报推荐会重新读取。其余归档分批复核，每周覆盖一次。抓取失败时尽量保留上次的正文，标记为受限、付费或需登录的内容会跳过复用。已离开当前公开列表的文章会从缓存移除。

[pages.yml](../.github/workflows/pages.yml) 可独立运行采集管线。

- `push` 到 `main`（`app/`、`web/`、`seeds/`、`sql/` 等路径变化）会自动重跑管线。维护者仓库的自动发布还会对比线上版本，文章总数或任一频道条目数缩水、日报日期倒退或核对失败时，保留线上归档。
- 每天 00:17 UTC（08:17 北京时间）定时重跑一次。
- 手动触发 `pages.yml` 会直接发布独立采集结果，适合首次部署或使用自己的信源。

> 本仓库的 `build` 任务运行在维护者的 self-hosted runner 上（标签
> `self-hosted, macOS, ARM64, discovery-one`），因为模型与部分信源只在维护者内网可达。
> 你不是维护者时，把 `pages.yml` 的 `runs-on` 改回 `ubuntu-latest`，并换用公网模型端点。
> self-hosted runner 只在定时或推送时启动任务；机器不在线时任务会排队等待。
> macOS 上还需安装 GNU tar（`brew install gnu-tar`）：`upload-pages-artifact` 在上传
> 步骤调用 `gtar`，GitHub 托管的 macOS runner 预装了它，自建 runner 默认没有。

密钥只放在 Actions 里，不写进代码、`.env.example` 或页面：

```bash
gh secret set LLM_API_KEY --repo OWNER/REPO
gh variable set LLM_BASE_URL --repo OWNER/REPO
gh variable set LLM_MODEL --repo OWNER/REPO
gh secret set JINA_API_KEY --repo OWNER/REPO
gh secret set X_BEARER_TOKEN --repo OWNER/REPO
gh secret set YOUTUBE_API_KEY --repo OWNER/REPO
```

没有模型时，标题翻译、AI 摘要和评分榜都为空；没有 X / YouTube token 时，这两类信源记
`auth` 错误并跳过。新快照只导出推送渠道标识、名称与开关。升级前务必[迁移历史配置和备份](delivery-security.md)，重新生成旧快照。
fork 的仓库默认不启用定时工作流，需要到 Actions 页手动启用。

每次运行的成本由 `ANALYZE_BUDGET`、`TRANSLATE_BUDGET`、`SCORING_BUDGET` 控制：规则分析
覆盖全部信号，模型只处理最新的预算内条目（Pages 工作流默认 200 / 60 / 200）。本地常开
部署可以把它们调大，让历史条目也获得翻译和评分。模型调用按 `LLM_CONCURRENCY`（默认 6）并发执行；采集与正文抓取分别按
`COLLECT_CONCURRENCY`、`READER_CONCURRENCY`（默认 4）并发，数据库写入仍保持单线程。

### 用户自部署

克隆仓库，复制 `.env.example` 为 `.env`，填自己的信源与密钥，然后：

```bash
make install
make seed-full        # 载入完整示例信源
make run              # 跑一轮管线（抓取 + 快照）
make api              # 本地工作台 http://localhost:8080/app/
```

需要每天自动跑时，用 `python -m app.worker --loop` 常驻（Docker 的 `worker` 服务，
或 [deploy/](../deploy/) 里的 launchd / systemd 模板）。用户的 `.env`、数据库和快照都在
本机，不进入仓库。

## 6. 自检

```bash
make doctor
# 或
.venv/bin/python -m app.cli doctor --network
```

检查项：Python 版本、目录可写、数据库与 schema、seeds、时区、cron、端口、磁盘、内存、
demo/正式模式、模型端点、飞书配置、Webhook / 邮件配置、SSRF 防护自检。失败项会给出修复建议。

## 7. 数据与重置

- SQLite：`data/discovery.db`（WAL 模式，旁边会有 `-wal` / `-shm`）。
- 工作台发布：`site/app/`（`make web-app` 生成）；日报 Markdown 在 `site/briefs/`。
- 演示数据刷新：`make demo` 会重新给合成信号打时间戳。
- 完全重置：

```bash
docker compose --profile demo down -v      # 容器模式（删除数据卷）
rm -rf data site/app
```

> `0.1.x` 没有迁移框架。修改 `sql/schema.sql` 后，开发环境建议重建数据库；
> 生产环境请自行备份并按版本升级。

## 8. MySQL 说明

容器模式已包含 MySQL 8.4。若使用外部 MySQL：

```ini
DB_URL=mysql://user:password@host:3306/discovery
```

要求：库已创建、`utf8mb4` 字符集、账号有建表与读写权限。首次启动会自动建表；
索引重复创建的错误会被忽略。`cryptography` 已随依赖安装，用于 MySQL 8 的
`caching_sha2_password` 认证。数据库连接不经过 SSRF 检查（它是运维配置，不是用户输入）。

## 9. 常见问题

| 现象 | 原因 / 处理 |
| --- | --- |
| `Read-only file system: '/data'` | SQLite 相对路径写成三个斜杠即可；绝对路径要四个斜杠 |
| 端口被占用 | 改 `API_PORT`，或 `lsof -i :8080` 停掉旧进程 |
| MySQL 认证失败 | 检查 `DB_PASSWORD` 与 compose 环境变量是否一致；旧数据卷需 `down -v` |
| 抓取报 `blocked_ip` | 目标解析到私网/回环/云元数据地址，属于预期防护；换公开源 |
| 抓取报 `blocked_port` | 默认只允许 80/443；确有需要时改 `FETCH_ALLOWED_PORTS` |
| 工作台打不开 | 先 `make demo` 或 `make run --collect`；确认已 `make web-app`，并访问 <http://localhost:8080/app/> |
| `FileNotFoundError .../sql/schema.sql` | 非 editable 安装时把 `DISCOVERY_ROOT` 指向仓库根目录，或 `pip install -e .` |
| 日报为空 | 信号都早于 24 小时窗口；`make demo` 刷新时间戳 |
| 模型调用失败 | `doctor --network`；补齐 `LLM_BASE_URL` / `LLM_MODEL`；失败会自动退回纯规则打标 |
| 飞书发不出 | 自建应用权限、`chat_id` 是否属于同一租户，见 [feishu.md](feishu.md) |
| 接入探测无候选 | 目标可能是 JS 渲染、登录墙、验证码或反爬页面——不在支持范围 |

## 10. 生产建议

- `DEMO_MODE=0`，`ADMIN_TOKEN` 使用长随机值，不暴露到公网。
- 反向代理加 TLS；API 与站点分开域名。
- 定期备份 MySQL；`site/` 可重建，不必备份。
- 出站网络限制为 80/443，禁止访问内网段（应用层已拦截，网络层再加一层）。
- 对 `/api/onboarding/*` 额外加访问控制（IP 白名单或网关鉴权）。
- 关注 worker 日志与 `job_runs` 表；失败来源会写入 `sources.last_error`。
