# 架构

## 1. 总览

```text
                 ┌─────────────────────────────┐
  public feeds → │ worker                      │
  JSON APIs      │ collect → tag → channels    │──→ MySQL / SQLite
  sitemaps       │ → brief                     │
                 └──────────────┬──────────────┘
                                │ briefs + reader payloads
                                ▼
   ┌──────────────┐      ┌─────────────────┐      ┌───────────────────┐
   │ api :8080    │      │ site/app        │      │ Feishu (optional) │
   │ FastAPI      │◄─────│ React workbench │      │ card delivery     │
   └──────┬───────┘      └─────────────────┘      └───────────────────┘
          │ same query layer
   ┌──────▼───────┐
   │ MCP stdio     │  Claude Desktop / Claude Code
   └──────────────┘
```

## 2. 模块

| 模块 | 职责 |
| --- | --- |
| `app/config.py` | 环境变量与路径；加载 `.env` |
| `app/db.py` | SQLite/MySQL 适配、schema、索引、幂等 upsert |
| `app/fetch.py` | SSRF 安全 HTTP（协议/端口/IP/重定向/大小/超时） |
| `app/collectors/` | rss / jsonapi / html_list / sitemap / jina / x_api / youtube_api / browser |
| `app/pipeline/collect.py` | 规范化、URL/标题/guid 去重、写入、源状态 |
| `app/taxonomy/` | 词表加载、topics/entities/regions/evidence/relevance |
| `app/llm.py` | 可选 OpenAI 兼容增强（失败自动退回规则） |
| `app/channels/` | 规则引擎、物化 `channel_entries`、`matchedVia` |
| `app/query.py` | REST/MCP 共用的只读查询与序列化 |
| `app/reader/`、`app/livefeed.py` | [文章正文提取、双语对照与文内视频](reading-articles.md) |
| `app/brief.py` | 日报/周报 Markdown + 结构化负载 |
| `app/onboarding/` | robots、探测、试跑、保存 |
| `app/sources_admin.py` | `sources apply`、OPML 导入、源健康 |
| `app/api.py` | FastAPI、鉴权、`/mcp`、工作台静态资源 |
| `app/mcp_server.py` | MCP JSON-RPC（stdio 与 HTTP 共用） |
| `app/delivery/` | 飞书卡片、通用 Webhook、SMTP 邮件、共享 digest |
| `app/worker.py` | 编排与 cron 循环 |
| `app/doctor.py` | 自检 |

## 3. 数据模型

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `sources` | `source_id`, `type`, `url`, `tier`, `enabled`, `config`, `last_*` | 信源 |
| `signals` | `signal_id`, `url_key`(unique), `dedup_key`(unique), `title`, `summary`, `published_at`, `topics`, `entities`, `regions`, `relevance`, `analysis` | 信号 |
| `channels` | `channel_id`, `regions`, `status` | 频道 |
| `channel_sources` | `(channel_id, source_id)` | 专有源 |
| `channel_rules` | `rule_id`, `mode`, `conditions` | 规则 |
| `channel_entries` | `(channel_id, signal_id)`, `matched_via` | 物化归属 |
| `briefs` | `kind`, `day`, `markdown`, `html_path` | 日报/周报 |
| `job_runs` | `job`, `status`, `stats` | 运行记录 |
| `onboarding_runs` | `url`, `status`, `result` | 接入探测记录 |

JSON 字段以 TEXT 存储（SQLite/MySQL 都可移植）；时间统一为毫秒时间戳；
地区用 `,us,eu,` 形式存储，便于 `LIKE '%,us,%'` 过滤。

## 4. 流水线

```text
collect_all
  → collectors.collect(source)
  → store_item：规范化 / 去重 / 写入 signals(analysis='{}')
analyze_pending
  → tag_text（规则）→ 可选 llm.enrich → 写入 topics/entities/evidence/relevance/regions
recompute_channels
  → load_channels → 对每个 signal × channel 计算 matchedVia → 重建 channel_entries
build_daily / build_weekly
  → 按频道取时间窗内信号 → Markdown + 结构化负载 → briefs 表 + site/briefs/*.md
send_daily（可选）
  → 拼卡片 → tenant token → im/v1/messages
```

所有步骤都可单独执行；`worker` 只是按顺序编排，并在周一额外生成周报。

## 5. 存储

- 默认 SQLite（WAL），零配置，适合单机与演示。
- MySQL 8 用于容器/多进程部署；`DB_URL` 切换，SQL 保持同一份。
- 不用 ORM：SQL 显式、可审计；写路径避免方言特有语法（`ON CONFLICT` 等）。
- 幂等策略：种子写入容忍并发重复；信号靠唯一索引去重。

## 6. 查询与 MCP

`app/query.py` 是唯一读路径：

- REST：`/api/signals`、`/api/channels`、`/api/stats`、`/api/briefs` 等。
- MCP：`search_signals`、`get_signal`、`stats` 等 10 个只读工具。
- 输出原则：标题 + 摘要 + 链接 + 元数据；不返回全文；检索默认 compact（摘要截断）。
- MCP 通过 stdio 或 `POST /mcp` 提供同一套 JSON-RPC；`initialize` / `tools/list` /
  `tools/call` / `ping` 已实现，通知消息返回 202。

设计稿里的 Provider 抽象（本地 / 远程托管 API）目前只实现了本地 Provider；
远程 Provider 与 API Key 配额是后续工作。

## 7. 安全边界

| 边界 | 控制 |
| --- | --- |
| 用户提交 URL（接入） | SSRF 全套校验 + 每跳重定向校验 + 固定 IP |
| robots.txt | 探测、保存、每次采集都检查；禁止即失败，无 override |
| 抓取内容 | 只存标题/摘要/链接；HTML 清洗；不执行 JS |
| 写接口 | `ADMIN_TOKEN` Bearer；为空即关闭 |
| MCP | 只读工具；不暴露接入写操作 |
| 密钥 | 部署凭据通过环境变量或私有挂载提供。推送面板配置存入独立私有目录，数据库只保存引用和开关。模型与集成配置保存在受限文件中。旧库及备份须按[迁移说明](delivery-security.md)处理。 |
| 内容 | 不转存图片/全文；来源链接保留 |
| 数据库 | 与生产数据物理隔离；Lite 无用户体系 |

## 8. 部署

| 服务 | 端口 | 备注 |
| --- | --- | --- |
| `api` | 8080 | REST + `/mcp` + 工作台 `/app/` |
| `worker` | — | 启动后立即跑一次，之后按 `DAILY_CRON` |
| `mysql` | 3306 | 仅容器网络 |

扩展方向：API 无状态，可水平扩；worker 应单实例（频道重算与出刊是写操作）；
SQLite 模式只能单机。工作台是 `site/app` 的静态资源，由 API 同源提供，写接口才能生效。

## 9. 设计取舍

- **SQLite 默认**：让“clone 下来就能看”成为真的，而不是先装 MySQL。
- **工作台与 API 同源**：React 工作台由 API 在 `/app/` 提供，读走 `/api`，写走同源鉴权，无需代理。
- **规则优先、LLM 可选**：打标结果可解释、可离线复现；LLM 只做增强，失败不阻塞。
- **接入写接口与 MCP 分离**：agent 能读，不能替你加源。
- **不实现阅读器/账号/评论**：与“治理层 + 接入层”的定位保持一致。
