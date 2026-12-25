# 信源：类型、配置与合规

Discovery One 只支持**公开、无需登录、无付费墙**的结构化来源。所有抓取都经过
`app/fetch.py` 的 SSRF 防护，并保留 `User-Agent` 标识。

## 1. 支持的类型

| 类型 | 适用 | 必需配置 |
| --- | --- | --- |
| `rss` | RSS / Atom feed | 无 |
| `jsonapi` | 公开 JSON 列表接口 | `items_path` + 字段映射 |
| `html_list` | 静态 HTML 列表 | `item_selector` + `link_selector` |
| `sitemap` | sitemap.xml / sitemap index | 可选 `url_pattern` |
| `jina` | JS/反爬列表页，经 Jina Reader | `link_path_include` 等过滤 |
| `x_api` | X 官方 API v2 | `X_BEARER_TOKEN` |
| `youtube_api` | YouTube Data API v3 | `YOUTUBE_API_KEY` + `channel_id` |
| `browser` | Playwright 渲染 JS 列表页 | 可选 `browser` extra + Chromium |
| `hackernews` | Hacker News 官方 Firebase API（生产链路） | 无 |
| `uda_xhs` | 小红书 UDA 订阅源批次（生产链路） | `UDA_API_TOKEN` + OBS 只读凭证 |

不支持：登录后内容、付费墙、验证码、需要绕过反爬的站点，以及小红书 / 公众号等无公开 API 的平台。
小红书走生产同一条 UDA 订阅链路（见 §10），不做站内采集；公众号等无公开 API 的平台仍不支持。
X 只支持官方 API，不做网页抓取；JS 列表页可以尝试 `jina`（需 key）。

### cadence（按源节流）

`config.cadence_minutes` 声明该源的采集间隔（分钟），`collect_all` 在
`last_status=ok` 且未到间隔时跳过它；`python -m app.cli collect --force` 可强制重抓。
`config.cadence` 仍是给前端展示的文案（如「每日」「实时」），两者可以一起写：

```json
{ "cadence": "每日", "cadence_minutes": 1440 }
```

### hackernews（生产链路）

只走官方 Firebase API（`hn.algolia.com` 在集群代理上不可用），规则与生产一致：

```json
{
  "source_id": "hackernews-firebase",
  "name": "Hacker News (AI)",
  "type": "hackernews",
  "url": "https://hacker-news.firebaseio.com/v0",
  "config": {
    "platform": "hn",
    "lists": ["topstories", "showstories"],
    "max_items_per_list": 30,
    "min_score": 3,
    "lookback_hours": 48,
    "cadence_minutes": 1440,
    "content_type": "article"
  }
}
```

标题或正文命中 AI 关键词才入选；去重键为 `hn:<id>`；讨论链接、分数、评论数和作者
写入摘要。README 里说的正文抓取仍由本机 `app.reader` 完成。


### jina（可选）

Jina Reader 把网页渲染成 markdown，Lite 只从列表页抽标题、摘要和链接，不抓正文：

```json
{
  "source_id": "example-news",
  "name": "Example News",
  "type": "jina",
  "url": "https://example.com/news",
  "tier": "media",
  "license": "terms-review-required",
  "notes": "Jina Reader; verify terms.",
  "config": {
    "content_type": "article",
    "max_items": 30,
    "link_path_include": ["/news/"],
    "link_path_exclude": ["/tag/"],
    "link_host": "example.com"
  }
}
```

- `JINA_API_KEY` 可选；不填时走匿名额度，容易 401/429，错误会提示配置 key。
- `link_path_include` / `link_path_exclude` 支持子串或正则；不配时默认同域 + 路径深度启发式。
- 源 URL 仍会先做 robots.txt 与 SSRF 校验；Jina 只拿到公网地址。
- Jina 只解决“取回页面”，不解决站点专用结构；个别站点可能需要专用 parser。

### x_api / youtube_api（可选）

X 与 YouTube 走平台官方 API，不抓页面 HTML，也不下载媒体或字幕：

```json
{
  "source_id": "x-example",
  "name": "Example (@example)",
  "type": "x_api",
  "url": "https://x.com/example",
  "config": {"max_items": 20, "include_replies": false}
}
```

```json
{
  "source_id": "youtube-example",
  "name": "Example YouTube",
  "type": "youtube_api",
  "url": "https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx",
  "config": {"channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx", "max_items": 20}
}
```

- X：官方 API v2，需 `X_BEARER_TOKEN`；默认排除转推和回复。集群无法直连 `api.x.com` 时，把 `X_API_BASE` 指向兼容网关。
- YouTube：官方 Data API v3，需 `YOUTUBE_API_KEY`；读频道 uploads 播放列表，配额消耗低。只取标题、描述和链接，**不取字幕/转写**；需要字幕时另用 yt-dlp/ASR。
- 两个 API 都不依赖 robots.txt（不抓页面），但凭证必须由部署者自备，不能共用公共 key。

### browser（可选）

用于 JS 渲染列表页（生产 `render_list`）：

```json
{
  "source_id": "example-newsroom",
  "name": "Example Newsroom",
  "type": "browser",
  "url": "https://example.com/newsroom",
  "config": {
    "content_type": "article",
    "max_items": 20,
    "link_path_include": ["/blog/"]
  }
}
```

安装：

```bash
pip install -e ".[browser]"
playwright install chromium
```

- 浏览器不可用或启动失败时默认回退到直连 HTML（`fallback_direct: true`），所以 SSR 页面仍能工作。
- 渲染时会对每个请求做公网地址校验，私网/回环请求会被中止；浏览器仍应只用于管理员确认过的源。
- `BROWSER_EXECUTABLE_PATH` 可指向已有的 Chrome/Chromium（例如 Playwright 下载失败时使用缓存版本）。
- 只抽标题、摘要和链接，不下载媒体。

## 2. 源记录字段

```json
{
  "source_id": "openai-news",
  "name": "OpenAI News",
  "type": "rss",
  "url": "https://openai.com/news/rss.xml",
  "tier": "official",
  "license": "terms-review-required",
  "notes": "Verify feed URL and terms before production use.",
  "config": {"content_type": "article", "max_items": 30}
}
```

| 字段 | 说明 |
| --- | --- |
| `source_id` | 稳定唯一 id，建议 `域名-类型` |
| `tier` | `official` / `media` / `research` / `industry` / `government` / `policy` / `community` / `code` |
| `license` | 条款标记；示例源统一写 `terms-review-required` |
| `config.content_type` | `article` / `paper` / `product` / `policy` / `page` |
| `config.max_items` | 单次最多写入条数，默认 60 |
| `config.website` | 仅前端展示用的原站链接（网站首页/节目页/账号主页）；采集器忽略 |
| `config.max_bytes` / `config.timeout` | 仅 RSS：按源覆盖全局抓取上限（播客大 feed 可设 `8388608` / `30`） |
| `config.date_policy` | `fetch_time`（默认）/ `strict`。`strict` 下无真实日期的条目不会继承抓取时间，而是按 30 天前处理，避免旧文章冒充新内容；`fetch_time` 用于 GitHub Trending、Papers with Code 等天然以抓取时刻为准的排行榜源 |
| `config.title_exclude_regex` | RSS / HTML 列表标题过滤；可用于剔除已知过期或误收的条目 |
| `config.content_selector` | 仅 `article`：正文容器的 CSS 选择器，如 `div.post-content`；命中不到时自动回退通用规则 |
| `config.content_remove` | 仅 `article`：在正文内额外剔除的选择器列表（最多 8 个），如 `["div.cmplz-cookiebanner"]` |
| `enabled` | 0/1；接入 Agent 保存的源默认 0，试跑确认后再启用 |

### 按源定位正文

正文抽取先找 `article` / `main` / `.post-content` 等容器里纯正文段落最多的一块，再删除
侧栏、相关阅读、Cookie 弹窗等噪声；类名只表示布局的容器（例如 WordPress 的
`div.main.right-sidebar`，意思是"右侧有栏")不会被当成侧栏删掉。少数站点靠通用规则
仍会抓错（杂志主题、SPA 外壳、弹窗遮住正文），这时在源配置里写：

```json
"config": {
  "content_type": "article",
  "content_selector": "div.post-content",
  "content_remove": ["div.cmplz-cookiebanner", "div.off-canvas-content"]
}
```

选择器失效（站点改版）时会自动回退通用规则，不会把正文变空。抽取规则升级后
`signals.extract_rev` 会让旧正文在下一轮 `run` 中重新抓取。

## 3. jsonapi 配置

```json
{
  "items_path": "data.items",
  "title_field": "title",
  "url_field": "url",
  "summary_field": "description",
  "published_field": "created_at",
  "guid_field": "id",
  "content_type": "article",
  "max_items": 50
}
```

- `items_path` 是点号路径，支持列表下标（`data.0.items`）。
- 若列表项里的 URL 为空但接口有稳定 id，可用 `url_template`，例如：
  `"url_template": "https://news.ycombinator.com/item?id={objectID}"`。
- `base_url` 可把 `/path` 形式的相对链接补全。
- 字段名按实际情况填写；探测 Agent 会自动推断常见字段。

## 4. html_list 配置

```json
{
  "item_selector": "article",
  "link_selector": "h2 a",
  "title_selector": "h2 a",
  "summary_selector": "p",
  "published_selector": "time",
  "published_attr": "datetime",
  "link_path_include": ["/news/20\\d\\d/"],
  "link_path_exclude": ["/tag/"],
  "content_type": "article",
  "max_items": 40
}
```

- `link_path_include` / `link_path_exclude` 是作用于链接路径的正则（字符串或列表），用来把分类页、标签页、导航链接从文章链接里分出来。
- 卡片本身就是 `<a>`（如图片瓦片网格）时，`item_selector` 可直接选 `<a>`，`link_selector` 保留 `a` 即可，采集器会用节点自身的 href。
- 卡片标题常见的前后日期（`Dec 8, 2026 …`）会被自动去掉。

内置 `list_parser` 目前支持智谱研究页（`zhipu_research`，读取 Next.js 序列化数据）；Qwen 的 `/research` 已不暴露列表，使用其官方博客 RSS 作为替代 URL。
只保存列表页上的标题、摘要和链接，**不抓取条目正文**。如果站点改版，选择器会失效；
`doctor` 不检查选择器，需要看 `sources.last_error` 与 `collect` 输出。

## 5. sitemap 配置

```json
{
  "url_pattern": "/blog/",
  "content_type": "page",
  "max_items": 60
}
```

sitemap 没有标题，标题由 URL slug 推导；适合 URL 可读的站点。sitemap index 会递归最多
5 个子 sitemap。含 DTD/ENTITY 的 XML 会被拒绝（防实体膨胀）。

## 6. 去重

- `url_key`：规范化 URL（去 fragment、utm、尾斜杠）的 SHA-256，全局唯一；
  不同源指向同一篇文章时只保留第一条。
- `dedup_key`：源内去重，优先用 feed 的 guid / 条目 id，其次 URL，最后标题指纹。
- 去重发生在写入前；`collect` 统计会给出 `new` 与 `duplicate`。

## 7. 合规清单（每个源都要过一遍）

- [ ] 该源明确允许聚合/转载，或仅以标题+摘要+链接形式引用？
- [ ] 是否只使用标题、短摘要与原文链接？
- [ ] 是否避免转存图片、全文、PDF？
- [ ] 是否保留来源名称与原文链接？
- [ ] 是否遵守 robots.txt 与抓取频率？
- [ ] 是否需要署名或特定链接形式？
- [ ] 是否有撤回/删除请求的处理方式？

> 示例源列表不是法律意见，也不构成对任何站点的授权。部署者自负合规责任。
> 不确定的源不要启用。

## 8. 添加源

### 方式 A：工作台与种子文件

工作台的「订阅」页可以启停信源；批量编辑用种子文件：

- 种子文件是数组或 `{sources: [...]}`，字段与 `seeds/sources.demo.json` 一致；
- 列表给读者展示「原站」链接：RSS/API 自动取 URL 的站点根域，X/YouTube 取账号页；
  播客等平台 feed 可在配置里填写 `config.website` 指向节目页，避免把 feed 地址当成网站；
- 修改后运行 `python -m app.cli sources apply <file>` 落库；
  默认按种子里的 `enabled` 更新，`--keep-enabled` 保留数据库启停状态；`--dry-run` 先看计划；
- `--prune` 会把文件里不存在的现有源设为 disabled，不会删除；
- 网络探测仍用 CLI（`python -m app.cli onboard <url>`），复用 SSRF 与 robots.txt 校验。
- 新增时按 URL 给出连接建议：X 链接提示 `X_BEARER_TOKEN` 与 Grok Bot 常驻服务替代，
  YouTube 链接提示 `YOUTUBE_API_KEY` 与无 key 的频道 RSS，Jina / 浏览器 / 直连也会列出依赖和替代方案。

### 方式 B：接入 Agent（推荐用于自动探测）

```bash
export ADMIN_TOKEN=...
python -m app.cli onboard https://example.com/news
python -m app.cli onboard https://example.com/news --trial 0
python -m app.cli onboard https://example.com/news --save 0 --confirm-license
# 再启用：
python -m app.cli onboard https://example.com/news --save 0 --confirm-license --enable
```

完整流程与安全说明见 [onboarding-agent.md](onboarding-agent.md)。

### 方式 C：写进 seeds / apply

把源加到种子文件后应用：

```bash
python -m app.cli sources apply seeds/sources.demo.json --dry-run
python -m app.cli sources apply seeds/sources.demo.json
```

`seed` 仍然可用；`sources apply` 更明确地返回新增 / 更新 / 停用数量，并支持 `--prune`。

### OPML 导入

```bash
python -m app.cli sources opml feeds.opml --out sources.opml.json
python -m app.cli sources apply sources.opml.json --dry-run
python -m app.cli sources apply sources.opml.json
```

OPML 中重复的 `xmlUrl` 会去重；`htmlUrl` 写入 `config.website`，列表会展示原站而不是 feed。

### 图形化选源

`tools/source-picker.html` 是一个离线单文件工具，按类别浏览、搜索并勾选源：

1. 浏览器直接打开 `tools/source-picker.html`；
2. 左侧按类别筛选，右侧勾选，底部实时显示数量与推荐区间（15–20）；
3. 「预览 JSON」检查内容，然后「下载 JSON」得到 `sources.demo.json`；
4. 用它替换 `seeds/sources.demo.json`，运行 `make seed` / `make test`。

默认 20 个与当前 seeds 完全一致，导出的字段、顺序和 `notes` 可直接落库。已排除源保留在工具里并标注原因，不可勾选。

> **生产源全量目录是内部数据**，放在 `.local/source-catalog.html`（已 gitignore，不进公开仓库）。
> 它按依赖层级整理生产库 155 个源（XHS 已移除），可导出完整清单或 Lite 种子；
> 公开仓库里的 `tools/source-picker.html` 只含公开示例源。发布前按 `legal-gate.md` 核查。

### 完整示例 profile（113 个源）

仓库包含 `seeds/sources.full.json`、`channels.full.json`、`data.full.json`，用于展示 113 个信源与 3 个频道的完整站点：

```bash
make demo-full
# 或
python -m app.cli sources apply seeds/sources.full.json
```

这只用于本地 / 私有演示。`seeds/*.full.json` 含真实站点 URL；把仓库转 public 前必须逐项复核发布方条款与 robots.txt，必要时删除该 profile。

### 私有部署 profile

如果不想把生产清单放进仓库，可继续把文件放在 `.local/seeds/` 并在 `.env` 指向：

```ini
SOURCES_FILE=.local/seeds/sources.private.json
CHANNELS_FILE=.local/seeds/channels.private.json
DATA_FILE=.local/seeds/data.private.json
```

`.local/` 已被 gitignore，`seeds/sources.demo.json` 等公开示例保持不变。私有 seeds 只应包含 Lite 可直接采集的直连源；Jina、代理、渲染、平台订阅源需要对应适配器后再加入。
删除这三行即可回到公开 demo；Docker 私有 profile 需要把 `.local/` 以只读方式挂载进容器，不要把私有清单打进镜像。

已存在的 `source_id` 会更新名称、URL、层级、notes 和 config，但不会覆盖 `enabled`（除非 `seed --refresh`）。

> 示例源清单只做新增/更新，不会删除库里已有的源。把一套新清单切进已有数据库时，
> 先用 `SELECT source_id FROM sources` 对比，备份后手动删除不再保留的 `source_id`；
> 演示库可以直接删除 `data/discovery.db` 后重新 `make demo`。

### 方式 D：直接写数据库

```sql
INSERT INTO sources (source_id, name, type, url, tier, enabled, license, notes, config,
                     last_fetched_at, last_status, last_error, created_at, updated_at)
VALUES ('example-rss', 'Example', 'rss', 'https://example.com/feed', 'media', 1,
        'terms-review-required', '', '{"max_items":30}', 0, '', '', 0, 0);
```

## 9. 抓取行为

- 超时 `FETCH_TIMEOUT_SECONDS`（默认 15s），响应上限 `FETCH_MAX_BYTES`（默认 2 MiB），
  最多跟随 `FETCH_MAX_REDIRECTS`（默认 4）跳转，每跳重新做 SSRF 校验。
- RSS 源可在 `config` 内用 `max_bytes` / `timeout` 单独放宽上限（例如播客 feed）；SSRF 与
  robots 校验不变。
- 不使用压缩（`Accept-Encoding: identity`），避免解压炸弹。
- 每个源一个请求；不并发抓同一站点，不做重试风暴。需要更复杂的限速时在反向代理或
  调度层加。
- **每次采集前都会读取并遵守 robots.txt**；被禁止的路径会以 `robots_disallow` 失败，没有 override。
- 失败写入 `sources.last_error`，不会中断其他源。

## 10. 小红书：UDA 订阅源批次（生产链路）

小红书匿名主页已跳登录、签名路线会被服务端拒绝，因此与生产一致：不做站内采集，
账号由 UDA（通过 `UDA_API_BASE` 配置 HTTPS 地址）的订阅源通道按天采集，把每轮结果写成
`records.jsonl` 批次放在 OBS（桶 `crawl-l0`，前缀 `discovery-one/`）。本仓库负责取数、
入库和回执：

```
UDA 源列表（platform=xiaohongshu，前缀 UDA_SUBSCRIPTION_PREFIX）
  → 取 pending 批次（produced / replay_pending）
  → OBS GET <object_path>/records.jsonl（S3 SigV4）
  → 校验条数 + SHA-256（不一致：不写库，请求重放）
  → store_item 跨轮去重（guid=xhs:<note_id>）
  → 成功后 ack，推进 UDA 的交付游标
```

- 源行由采集自动登记（`type=uda_xhs`，`platform=xhs`，`enabled=1`，每日一次），
  与普通源一样参与频道、日报和本机 reader。
- 配置：`UDA_API_TOKEN`、`UDA_API_BASE`、`UDA_SUBSCRIPTION_PREFIX`、
  `UDA_BATCH_BUCKET`、`OBS_ENDPOINT` / `OBS_REGION`。OBS 凭证优先用 CCE Pod Identity
  （`HC_CONTAINER_*`），本地联调可用 `OBS_ACCESS_KEY_ID` / `OBS_SECRET_ACCESS_KEY`。
- `UDA_CHECKSUM_FALLBACK=1`：UDA 登记的 checksum 偶发错误但对象条数一致时允许入库并
  丢弃该批；条数不一致仍然拒收并请求 replay。
- 未回执的批次会被 UDA 重新交付，去重键保证不重复入库；未配置 token 时这一链路静默跳过，
  不影响其它源。
- 调度建议与生产一致：UDA 侧 03:00 采集，本仓库每日 05:00 之后消费；不配置的话随
  worker 的每日管线一起跑。

## 11. dev 环境：与生产共用同一套采集调度

dev 的每日原始内容抓取与生产完全一致——**同一批 CronJob、同一份 `src/` 代码与
collector 镜像、同一批源与清洗规则**，差异只在落库目标和前端交付：

```
生产 / dev 各自一套 CronJob（同一镜像、同一命令）
  → 各自的 MySQL（生产 ai_signal_prod / dev ai_signal_dev）
  → 开源工作台直接读 signals 表（本机 app.reader 解析正文、构建视图）
```

- 采集 CronJob 使用生产 collector 镜像，`envFrom: discovery-one-job-secrets`；
  dev 的 secret 指向 `ai_signal_dev`，所以同一套代码写进两套库，互不影响。
- 开源工作台（`app/`）与采集共用同一张 dev MySQL 的 `signals` / `sources` 表，
  正文解析、频道、日报仍由本仓库 `app.reader` 完成——这是 dev 与生产分开的部分。
- 与生产对齐的任务清单（18 个 CronJob）：`board-*`（5 个榜单）、`cover-refresh`、
  `job-daily`、`job-paper`、`job-hackernews`、`job-podcast`、`job-rankings`、
  `job-refresh`、`job-social`（生产暂停中，dev 同）、`job-source-probe`、
  `job-stackoverflow`、`job-video`、`job-weekly`、`uda-xhs`。新增任务时从生产
  CronJob 规格复制，只把 namespace/secret 换成 dev 的即可。
- 新增采集链路：**Hacker News**（Firebase API + AI 关键词清洗）与**小红书**
  （UDA 订阅批次 + OBS 回执，配置见 §10，dev 需要 `UDA_API_TOKEN`）。
- `MIRROR_*` 只读镜像（`app/pipeline/mirror.py`）保留为可选桥接：适用于无法
  运行 `src/` 采集（例如单独部署的开源版连不上生产库也不跑采集）的场景；
  dev/生产这种同构部署不需要它。

注意：`app/collectors/hackernews.py`、`app/pipeline/uda_xhs.py` 这类应用内采集器
服务于**独立开源部署**（只有本仓库、没有 `src/` 代码时）；集群里的 dev/生产
一律走 `src.jobs` / `src.uda_subscription`。
