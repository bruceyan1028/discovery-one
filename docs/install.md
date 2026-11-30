# 安装与部署

## 1. 环境要求

| 项 | 要求 |
| --- | --- |
| Python（本地运行） | 3.11+，推荐 3.13 |
| Docker（容器运行） | Docker 24+ / Docker Compose v2 |
| 磁盘 | 2 GB 以上（演示数据很小，日志与数据库会增长） |
| 端口 | 8000（站点）、8080（API）、3306（仅容器内 MySQL） |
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

启动顺序：MySQL 健康 → API 建表并载入演示数据 → worker 生成日报与站点 → web 提供静态页。

打开：

- 站点：<http://localhost:8000>
- 信源工作台：<http://localhost:8000/sources.html>
- 频道工作室：<http://localhost:8000/channels.html>
- API 文档：<http://localhost:8080/docs>
- 健康检查：<http://localhost:8080/api/health>

首次打开站点如果看到“站点还没有生成”，等 worker 跑完（一般 10–30 秒）后刷新。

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
make web          # http://localhost:8000
make api          # http://localhost:8080/docs
```

没有 `uv` 时：

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli serve-web
```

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
- 站点输出：`site/`（`channels/`、`signals/`、`briefs/` 为生成内容）。
- 演示数据刷新：`make demo` 会重新给合成信号打时间戳。
- 完全重置：

```bash
docker compose --profile demo down -v      # 容器模式（删除数据卷）
rm -rf data site/channels site/signals site/briefs site/index.html site/feed.xml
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
| 端口被占用 | 改 `WEB_PORT` / `API_PORT`，或 `lsof -i :8000` 停掉旧进程 |
| MySQL 认证失败 | 检查 `DB_PASSWORD` 与 compose 环境变量是否一致；旧数据卷需 `down -v` |
| 抓取报 `blocked_ip` | 目标解析到私网/回环/云元数据地址，属于预期防护；换公开源 |
| 抓取报 `blocked_port` | 默认只允许 80/443；确有需要时改 `FETCH_ALLOWED_PORTS` |
| 页面没有内容 | 先 `make demo` 或 `make run --collect`；再确认 `SITE_DIR` |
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
