# Discovery One × Discovery One 对齐方案

> 2026-12-04。目标：本地开源版 Discovery One 严格按 Discovery One 前端框架聚焦，后端补齐前端六大面板所需能力，并在「AI 打分」环节融合 AIHOT / TrendRadar 的成熟设计。
> 前端基准：`/Users/batlap/Library/uda-forwarder/discovery-one-workbench`（React 19 + Vite，单文件构建）。
> 参考研究：AI-Signal 仓库 `docs/transferable-tech-folo-trendradar-aihot.md` 第 2、3 节。

## 0. 结论先行

1. **产品面 = Discovery One 六个导航**（日报 / 平台聚合 / 频道 / 订阅 / 推送&接口 / Shared 占位）。不为前端不存在的界面投入后端；现有公开页保留，功能投入集中到工作台。
2. **两种运行形态，一套代码**：①**服务器托管**——官方站常驻服务，每日 cron 跑一轮管线，重建数据快照与页面，用户访问即当日数据；②**开源本地**——用户下载后在本机配置信源与密钥，本机跑管线，页面与数据都停留在用户设备，不出本机。二者共用同一构建产物与数据层，差别只在调度与可达性。
3. **数据层 = 每日重建快照 + 同源 API**（"混合"的具体含义）：每轮管线结束时生成 `site/data/discovery-one.json` 全量面板数据（日报/列表摘要/频道/信源/推送配置/manifest），首屏一次加载；正文、历史日报、写操作走同源 API 按需获取。Discovery One 通过**数据适配层**读数据：在线时读当日快照（附 ETag/版本），singlefile 离线版把快照内联进构建产物，二者失败时回退 demo 数据。
3. **评分链路三层**（融合 AIHOT + TrendRadar）：
   - L0 规则 `relevance`（已有）——只做粗筛与省钱，不再承担展示评分；
   - L1 **LLM 注意力分**（新）——AIHOT 五轴 × 内容类型权重 rubric，同模型双评分，「和数即仲裁」；
   - L2 **独立参与方热度**（新）——`heat = Σ 0.5^(距证据小时/24)`，48h 窗，参与方去重，趋势只比同 cohort；
   - 消费方：日报「AI 评分榜」（score + why + 来源圆标）、日报热点榜（heat + 徽标）、列表排序与浏览/入选双门槛。

## 1. 前端框架 → 后端契约总表

| 面板 | 前端要的 | 现状 | 动作 |
|---|---|---|---|
| 日报 | 日期轴 30 天；热点榜（id+heat）；热词云（term+heat+delta）；AI 概念股（三市场）；评分榜（id+score+why+sources[]） | 日报有 markdown/html，无 heat/词云/评分/行情 | 新增 `daily` 快照 + `/api/daily/{day}` |
| 平台聚合 | 8 个 cat（article/wechat/paper/video/podcast/x/hn/xhs）× 时间窗（全部/24h/7d/30d）× 未读筛选；列表行 = 来源+相对时间+中文标题+原文副题+AI 要点行 | content_type 粗类；无 cat；无 AI 要点 | cat 映射 + `ai_points` + 客户端未读 |
| 频道 | 频道卡（label/blurb/weekly/subs/on）+ 频道内条目 | 已有规则引擎与条目物化，最完整 | 补介绍字段与周条数派生 |
| 阅读器 | 六种视图：Essay/Paper/Video/Podcast/Thread/Note(HN 复用 Essay) | 只有静态详情页（摘要+证据+链接） | 正文层 + view 模型 + `/api/signals/{id}/view` |
| 订阅 | 频道订阅开关；8 平台信号源地图（逐源/整组接入、搜索高亮、cadence/fresh/count） | 源管理是 localStorage 草稿 + CLI 应用 | 服务端开关（单租户）+ 派生字段 |
| 推送&接口 | 5 渠道配置（masked）、时间表三选一、立即推送、测试发送、最后结果；MCP（endpoint/token/4 工具）；Agent Skill（manifest/scopes） | 飞书/webhook/邮件有，无面板读写/记录/测试；MCP 10 工具 | `delivery_logs` + 配置读写 + 测试发送 + manifest |
| Shared | 占位页 | — | 不实现 |

## 2. 数据模型改动（全部增量 ALTER，`schema_meta.version` 升至 2）

### 2.1 signals 扩展

```sql
ALTER TABLE signals ADD COLUMN cat VARCHAR(20);            -- article/wechat/paper/video/podcast/x/hn/xhs
ALTER TABLE signals ADD COLUMN view_type VARCHAR(20);      -- essay/paper/video/podcast/thread/note
ALTER TABLE signals ADD COLUMN title_zh VARCHAR(512);
ALTER TABLE signals ADD COLUMN summary_zh TEXT;
ALTER TABLE signals ADD COLUMN ai_points TEXT;             -- JSON: ["要点1","要点2","要点3"]
ALTER TABLE signals ADD COLUMN body TEXT;                  -- JSON blocks（reader 渲染用，见 §4）
ALTER TABLE signals ADD COLUMN view_meta TEXT;             -- JSON：作者/机构/时长/章节/推文串等
ALTER TABLE signals ADD COLUMN score REAL;                 -- L1 注意力分（显示分 = floor(均值)）
ALTER TABLE signals ADD COLUMN score_status VARCHAR(20);   -- pending/scored/refused/skipped/failed
ALTER TABLE signals ADD COLUMN scored_at BIGINT;
ALTER TABLE signals ADD COLUMN prompt_version VARCHAR(64);
```

### 2.2 新表

```sql
-- 每次评分调用一行（双评分 = 2 行；append-only，供校准与审计）
CREATE TABLE signal_scores (
  id VARCHAR(64) PRIMARY KEY,
  signal_id VARCHAR(64) NOT NULL,
  run_id VARCHAR(64) NOT NULL,        -- 同日同批评分 run
  attempt INTEGER NOT NULL,           -- 1 / 2 / 3(仲裁)
  axes TEXT,                          -- JSON {sig,nov,cred,reson,act}
  content_type VARCHAR(40),           -- 模型判定的七类
  total INTEGER NOT NULL,
  model VARCHAR(80) NOT NULL,
  prompt_version VARCHAR(64) NOT NULL,
  created_at BIGINT NOT NULL
);

-- 轻量事件簇（同一事件的多源报道合并为一个 heat 参与集合）
CREATE TABLE clusters (
  cluster_id VARCHAR(64) PRIMARY KEY,
  root_signal_id VARCHAR(64) NOT NULL,
  first_seen BIGINT NOT NULL,
  last_seen BIGINT NOT NULL,
  member_count INTEGER NOT NULL,
  participants TEXT,                  -- JSON: 参与方 key 列表（去重）
  heat REAL,
  updated_at BIGINT NOT NULL
);
CREATE TABLE cluster_members (
  cluster_id VARCHAR(64) NOT NULL,
  signal_id VARCHAR(64) NOT NULL,
  joined_at BIGINT NOT NULL,
  PRIMARY KEY (cluster_id, signal_id)
);

-- 每小时热度快照（趋势/徽标/修复用）
CREATE TABLE heat_snapshots (
  snapshot_at BIGINT NOT NULL,
  cluster_id VARCHAR(64) NOT NULL,
  heat REAL NOT NULL,
  complete INTEGER NOT NULL,          -- 该簇的源是否都在时效内成功抓取（cohort 可比）
  PRIMARY KEY (snapshot_at, cluster_id)
);

-- 投递记录（推送面板「最后结果」）
CREATE TABLE delivery_logs (
  log_id VARCHAR(64) PRIMARY KEY,
  channel VARCHAR(40) NOT NULL,       -- feishu/dingtalk/wecom/email/webhook
  kind VARCHAR(40) NOT NULL,          -- digest/test/manual
  status VARCHAR(20) NOT NULL,        -- ok/failed
  detail TEXT,
  created_at BIGINT NOT NULL
);
```

### 2.3 扩展字段

- `sources.config` JSON 增加：`platform`（8 平台之一）、`group`（媒体矩阵归并键）、`owner`（第一方渠道归并键）、`cadence`（分钟）。
- `briefs` 增加 `payload TEXT`（JSON：hot/keywords/top/stocks，供前端日报页直接消费）。
- 频道介绍字段复用 `channels.description`，`weekly`/`subs` 由查询派生（7 日条数 / 订阅人数），不落库。

## 3. AI 评分体系（核心章，融合 AIHOT + TrendRadar）

### 3.1 三层结构与职责

```
采集 → 规范化/去重 → L0 规则 relevance（topic/entity 命中，0-1）
                   → 聚类（轻量）→ L2 参与方热度（heat）
                   → L1 LLM 注意力分（五轴 rubric，双评分）→ score
                   → 阈值入选 → 日报 TOP / 列表排序 / 频道条目
```

- **L0 只做预算粗筛**：LLM 开启时，按 `relevance×时效` 排序取当日预算内（默认 200 条/天）送 L1；无 LLM key 时优雅降级——score 留空、日报评分榜隐藏（前端已有空态），其余功能照常。
- **L1 是展示分**：0-100 整数，卡片/榜单一律用 floor(两次均值)。
- **L2 是热度**：与 L1 独立计算，供热点榜与徽标；不参与评分。

### 3.2 五轴 × 内容类型权重（逐字对齐 AIHOT）

人设「事件注意力评分器」：把材料代表的事件对读者今天的注意力价值压成 0-100。读者画像写死在 prompt（AI 从业者/PM/创业者/开发者）。内部三步、只在心里完成：①识别事件与 7 类内容类型；②五轴各打 0-10：`sig` 实质份量、`nov` 信息增量、`cred` 证据强度、`reson` 共振面、`act` 可用性；③按类型权重合成（每行权重和=10）。

| 内容类型 | sig | nov | cred | reson | act | 我们的 cat 映射 |
|---|---|---|---|---|---|---|
| model_release | 3 | 2 | 2 | 2 | 1 | article/wechat/x |
| product_launch | 2 | 2 | 1 | 2 | 3 | article/wechat/x/xhs |
| tool_or_prompt | 1 | 2 | 1 | 2 | 4 | hn/xhs/podcast |
| research_paper | 5 | 3 | 1 | 0 | 1 | paper |
| industry_event | 3 | 1 | 2 | 4 | 0 | article/wechat |
| opinion_analysis | 1 | 3 | 1 | 4 | 1 | podcast/x/wechat |
| tutorial_explainer | 1 | 1 | 1 | 3 | 4 | video/podcast |

- cat 只用于给模型提示，**最终类型以模型三步识别为准**（与 cat 不一致时以模型为准写回）。
- 纪律（prompt 原文要点）：禁止五轴先平均、禁止凑整十、禁止输出理由。
- **噪声轴级硬上限**：客户案例 PR `sig≤4`、例行小版本 `sig≤3`、营销软文 `sig≤2`、只有预告 `nov≤3 且 cred≤4`、纯方法/刷分 `sig≤4 且 reson≤3`。
- **材料残缺分数≤30**；「有人声称某事」按较弱事件评。
- **事件口径校正**：先把材料还原为最强且被正文支持的事件再打分（短引用不降分；强事件+弱叙事以强事件为核心）。
- 输出契约：`{"attentionScore": 0}` 单字段。

### 3.3 输入脱敏（防凑分）

评分输入只给：北京时间、标题、截断正文（约 6000 字）。**不带**：信源名、tier、频道、旧分、门槛。prompt 明文禁止猜测来源身份。结构化分析（topics/entities/summary/ai_points）与评分**并行**、互不传参。

### 3.4 双评分与仲裁

- `SCORE_CALLS=2`，**同一模型顺序调两次**（第二次吃 provider prompt 缓存），每次独立落 `signal_scores`（attempt=1/2）。
- 入选判定：`s1 + s2 ≥ 2 × threshold`；显示分 `floor((s1+s2)/2)`。
- **和数即仲裁**（AIHOT 原设计，默认行为）。我们增加可选增强 `SCORING_ARBITER`（默认关）：`|s1−s2| ≥ 20` 时补第三次调用，取中位数——只治离群，不改变过线规则。
- 参数：温度 0.2、max_tokens 1024、超时 120s；内容拒答 → `refused`（不入选、不算失败）；无正文/仅标题 → `pending`，等待正文补齐后再评。
- prompt 版本 = `name@sha256[:10]`（覆盖 include 闭包），写入 `prompt_version`；改词即新版本，旧分不重算。

### 3.5 门槛体系

- 入选门槛 = `max(tier 阈值, cat 类别阈值)`，类别只抬不降：
  - tier：official 55 / research 55 / media 60 / community 65 / social 70（社交与社区源噪声高，抬门槛）；
  - cat：paper 50 / xhs 65 / x 65（重营销与大 V 吹票）。
- 双门槛分离（借鉴 TrendRadar）：
  - **浏览门槛 `browse_floor=40`**：低于此不进「平台聚合」列表（防转述刷屏），搜索仍可见；
  - **入选门槛**：过线进日报热点/评分榜候选；
  - **推送门槛 `push_floor=55`**：日报与频道推送只用入选集。
- 日报「评分榜」取当日 score top 10（并列按 heat、再按时间）。

### 3.6 独立参与方热度（L2）

- **参与方** = 独立主体，不是条目数：`source.config.group`（媒体矩阵）算 1 个、`source.config.owner`（公司自有渠道）算 1 个、否则按 `source_id`。
- 聚类（轻量、无 LLM）：同 `url_key` 必并；48h 窗内归一化标题 `Jaccard × SequenceMatcher ≥ 0.7` 并簇；后续可升级 LLM fact 归组（接口预留）。
- 公式：`heat = Σ_participants 0.5 ^ (距该参与方最近证据的小时数 / 24)`，窗口 48h；时间锚用 `published_at`（非抓取时间）。
- 入榜条件：参与方 ≥2 且 ≥1 个 official/research；取前 10。
- 徽标：`surge`（6h 新增 ≥3 且 ≥50%）、`new`（簇龄 <6h）、`rising`（较 6h 前 +15%）；趋势只比较两窗口都完整观测的 cohort（源落后 = 超 `max(3×cadence, 90min)` 无成功抓取则 `complete=0`）。
- 每小时快照 `heat_snapshots`；源追上后重算修复。
- 簇代表条目 = 被最多参与方报道者（平手取最早）——日报跳转用代表条目的 signal_id。

### 3.7 成本控制

- 缓存：`sha256(prompt_version + 标题 + 正文)` 命中即复用（含失败标记）。
- 每日预算：`SCORING_DAILY_BUDGET`（默认 200 条）+ token 上限；超预算按 `relevance×时效` 截断。
- 失败不标记、下次重试；连续失败 3 次熔断当日（借鉴 TrendRadar 的失败批次不标记 + AIHOT 的预算熔断）。
- 批量：评分按条目单次调用（保输入纯净），并发 4-6。

### 3.8 校准闭环（精简版 SelectBench）

- `seeds/gold.jsonl`：50-100 条起步、多放难例；字段 `{caseId, title, body, cat, sourceTier, gold: select|reject|either}`；`either` 两可不计分。
- `python -m app.cli eval-scoring --gold seeds/gold.jsonl --split development`：
  - 指标：coverage、accuracy、**completeAccuracy**（模型失败算错，不许失败把样本挤出分母）、selectRate；
  - 门槛扫描 40-90 步长 2（同一份双评分重放假想门槛）；
  - 输出报告到 `data/eval/scoring/`。
- 调法纪律：该选没选 → 改 rubric「必须正常评价」；误选 → 改「必须压住」；只有整体松/紧且错例贴门槛才动门槛——**先改标准再动门槛**。

### 3.9 落地文件

```
app/scoring/rubric.py      # 类型识别 + 五轴合成 + 阈值表
app/scoring/score.py       # 双评分调度、缓存、预算、落库
app/scoring/heat.py        # 聚类 + 参与方热度 + 快照
app/scoring/evaluate.py    # gold 评测 + 门槛扫描
app/prompts/scoring/score.md / prefilter.md
```

## 4. 阅读器数据层（六视图）

### 4.1 正文抓取降级链

1. feed 内嵌 content（`summaryIsBody` 判定为全文则直接用）；
2. 服务端抽取：trafilatura/readability（charset 三级：header → 探测 → utf-8）；相对地址补全；白名单清洗（去 script/iframe，仅放行视频 embed）；
3. Jina reader 兜底（复用现有 `collectors/jina` 的取数能力）；
4. 全部失败 → 阅读器显示「打开原文」，view 只含元数据。

浏览器渲染页不做 Readability-over-rendered（会丢真文），只删 page chrome。

### 4.2 视图判定与字段

| view | 判定 | view_meta 必含 |
|---|---|---|
| essay | article/wechat（默认） | author、filed、toc |
| paper | cat=paper 或 arXiv/DOI 站点 | venue、authors、affil、abstract、refs |
| video | cat=video / YouTube | channel、duration、analysis[{at,label,title,body}] |
| podcast | cat=podcast | show、duration、transcript[{at,who,text}] |
| thread | cat=x | name、handle、tweets[{text,media,quote,stats}] |
| note | cat=xhs | author、images/video、tags、likes |

- `body` 统一为 blocks JSON：`p/h/quote/sheet/eq/fig/table/list`，前端按视图渲染。
- `ai_points`（3 条要点）与 `summary_zh` 由既有 LLM 分析步骤产出（与评分分离调用）；无 LLM 时用规则摘要 + 原文标题。
- 生成策略：列表快照只带摘要字段；正文/view 由 `/api/signals/{id}/view` 懒加载，构建时对最近 N 条（默认 120）生成并入库，旧条目按需生成。

## 5. 日报面板数据

- `GET /api/daily/{day}` → `{date, hot:[{id,heat,badge,participants}], keywords:[{term,heat,delta}], top:[{id,score,why,sources[]}], stocks:[{name,code,price,pct,market}]}`。
- **热词**：用打标产出的 topics/entities 计数（不做分词依赖）；`heat=今日次数`，`delta=今日−昨日`；字号按 heat。
- **why**：评分后单独批量小调用（top≤20 一批）生成一句话理由，**不放进评分调用**（避免污染分数）。
- **股票**：可选模块，公开行情接口（腾讯）三市场，缓存 30 分钟；无网络时前端空态。建议 P2 再上。
- `brief` 生成时把该 payload 同时写 `briefs.payload`，快照与 API 共用。

## 6. 订阅 / 推送 / 接口面板

- **订阅开关**：开源版单租户，频道 `status` 与源 `enabled` 写库（替代 localStorage 草稿；保留导出种子能力）。API：`POST /api/channels/{id}/subscribe`、`POST /api/sources/{id}/toggle`、`POST /api/sources/bulk`（ADMIN_TOKEN）。
- **频道卡**：`weekly` 由 7 日 `channel_entries` 计数派生；`subs` 开源版显示为「本周 N 条」或直接省略（推荐派生，不造假数）。
- **推送面板**：5 渠道配置存 `config/settings.json`（secret 从 env 读，接口只回 masked）；`POST /api/delivery/test`、`POST /api/delivery/push`（手动）、`GET /api/delivery/logs`；时间表三选一映射到 worker cron 预设。
- **MCP**：保留现有 10 工具为超集，但 manifest 对外呈现前端承诺的 4 个：`daily_report` / `search_sources` / `subscribe_channel` / `read_article`（其余标 hidden）。`GET /api/mcp/manifest`。
- **Agent Skill**：静态 manifest（name/version/endpoint/scopes：`daily:read` `sources:read` `push:send`），`GET /api/skill/manifest`。

## 7. 信源看板与链路图

- 8 平台分组：`source.config.platform`，缺省按 type 推断（rss→article，jina→article/wechat，x_api→x，youtube_api→video，browser→article）。
- 展示字段：`cadence`（配置）、`fresh`（`last_fetched_at` 距今）、`count`（近 7 日条目数）、`on`（enabled）。
- 链路图数据：每平台 `enabled/total`、今日条数、热点数、评分榜条数、概念股数——由快照直接给。
- 搜索：前端现有规则（ASCII 前缀 + 中文子串）纯客户端过滤快照，无需后端。

## 8. 部署形态与前端接入

### 8.0 两种形态的差异（同一套代码、同一构建产物）

| | 服务器托管（官方站） | 开源本地（用户设备） |
|---|---|---|
| 服务 | `serve` 常驻：页面 + API 同源 | 用户本机 `serve`，仅本机可达；或 singlefile 直接打开 |
| 刷新 | 每日 cron 跑一轮 `run`，重建数据与页面 | 用户本机 `run`（可 loop / 系统定时），数据不出本机 |
| 数据 | 当日快照 + API（ETag/版本） | 同左；singlefile 版内联快照，零网络 |
| 账号 | 仍无账号体系，管理员写操作走 ADMIN_TOKEN | 同左，token 存本机配置 |

结论：快照不是「因为它是静态站」，而是**把每日一轮的读数据固化成版本化产物**——服务器形态靠它让首屏零拼接、支持 CDN/缓存，本地形态靠它让页面不依赖外网。

### 8.1 前端接入

1. **Discovery One 数据适配层**（唯一前端改动）：
   ```
   src/data/snapshot.ts
   优先级：window.__DISCOVERY_ONE_DATA__ → fetch('./data/discovery-one.json')
          → 失败回退现有 demo 模块
   ```
   各板面组件改为从 `useSnapshot()` 取数，类型与 `snapshot.schema.json` 对齐；demo 数据保留为兜底。
2. **快照生成**：`build_site()` 末尾追加 `_write_snapshot()`，输出 `site/data/discovery-one.json`（`{version, generated_at, daily, articles, channels, sources, delivery, mcp, skill}`）；articles 每 cat 限最近 200 条，正文不带（懒加载）。
3. **产物挂载**：Discovery One `npm run singlefile` 产物放 `site/app/index.html`；服务器形态读 `site/data/discovery-one.json`（每轮重建刷新，响应带 ETag）；本地 singlefile 用法把快照内联为 `window.__DISCOVERY_ONE_DATA__`。
4. **旧页面保留**：`site/index.html`、channels/signals/briefs 继续生成，作为公开面与 SEO 入口；工作台从侧栏进入。若后续决定收敛，再单独砍。
5. 缓存：快照 `Cache-Control: no-cache` + ETag（每日一变）；字体/logo 长缓存。
6. 每日刷新链路：`collect → analyze → score → channels → brief → site(快照+页面) → delivery`，`site` 步骤产出当日版本号，`/api/health` 回报 `snapshot_date`，前端侧栏可显示「数据截至 X」。

## 9. 分期路线

| 期 | 内容 | 验收 |
|---|---|---|
| P0 契约冻结（1-2d） | `snapshot.schema.json` + 生成器骨架 + Discovery One 适配层；服务器/本地两种取数路径都打通 | Discovery One 在服务器形态渲染当日快照、本地形态渲染内联快照；无快照时回退 demo；现有 94 测试全绿 + 快照 schema 测试 |
| P1 评分体系（3-5d） | §3 全部：rubric/双评分/门槛/热度/缓存预算；`/api/daily`；日报评分榜 | gold 50 条跑通；双评分落库；日报 top/heat/why 出数；无 key 降级正确 |
| P2 列表与阅读器（5-7d） | cat 映射、`ai_points`、view 模型、正文降级链、`/api/signals/{id}/view` | 8 cat 全部有卡片；Essay/Paper/Thread 完整渲染；Video/Podcast/Note 至少元数据级；正文抽取成功率 ≥80% 抽样 |
| P3 订阅/推送/信源（3-4d） | 开关服务端化、delivery_logs、测试发送、MCP/Skill manifest、链路图数据 | 面板读写闭环；测试发送有记录；manifest 可被前端渲染 |
| P4 校准与打磨（2-3d） | eval-scoring + 门槛扫描 + rubric 迭代、文档 | holdout completeAccuracy 报告；README/docs 更新 |

依赖顺序：P0 → P1 → P2 → P3 → P4；P2 的 cat 映射可与 P1 并行（不同文件）。

## 10. 决策点（需要拍板）

1. **数据接入**：推荐「每日重建快照 + 同源 API 懒加载 + singlefile 内联」；备选是全部走 API（更实时，但单文件本地形态失效、首屏请求多）。服务器形态下两者都成立，快照的额外价值在本地形态与缓存。
2. **旧静态站**：推荐保留（公开面/SEO），工作台作为新入口；若要「严格聚焦」也可下一步砍掉旧页，只留 `site/app`。
3. **LLM 预算与模型**：默认 OpenAI 兼容接口（deepseek 系）+ 200 条/天；无 key 全链路降级可用。
4. **股票行情**：建议 P2 可选接入；若开源版定位不需要，前端该 Tab 显示空态即可。

## 11. 风险与红线

- **协议**：AIHOT MIT 可参考实现细节；TrendRadar GPL-3.0、Folo AGPL-3.0 只借设计，不复制代码。
- **评分漂移**：任何 rubric 改动必须带 prompt_version 并跑 gold；不开无校准的门槛调整。
- **无账号定位**：未读/收藏走 localStorage；订阅/推送上限单租户，不做多用户体系。
- **成本**：评分是唯一新增 LLM 成本项，预算与缓存必须先行；日报 why 用小批量单独调用。
- **正文版权**：正文只做个人阅读缓存，公开站仍只展示摘要与链接（沿用现有 legal-gate 文档口径）。

## 12. 实施进度

- **P0 完成（2026-12-04）**：`app/snapshot.py` 生成 `discovery-one.snapshot` v1；`build_site()` 写 `site/data/discovery-one.json`；Discovery One 数据适配层（内联 → fetch → demo）与文章/频道/订阅接线；singlefile 内联快照。
- **P1 完成（2026-12-04）**：`app/scoring/` 落地——五轴×类型权重 rubric（双评分、和数仲裁、输入脱敏、噪声轴级上限）、tier/cat 门槛与浏览/推送双线、独立参与方热度（标题聚类 + `0.5^(h/24)`）、日报负载（hot/keywords/top）写入 `briefs.payload`、`/api/daily` 与 `/api/daily/{day}`、`app/scoring/evaluate.py` 校准器（completeAccuracy + 门槛扫描）与 `seeds/gold.example.jsonl`；Discovery One 日报面板接入快照。
- **P0.5 完成（2026-12-04）**：按开源本地体验修——Vite `base: './'`（`/app/` 子路径可用）；快照 loader 兼容 `./data` 与 `../data`；`make web-app` 构建并拷入 `site/app`（数据目录不复制，避免遮蔽）；站点首页加入「打开工作台」入口，`/app` 307 到 `/app/`；`DEMO_MODE` 且无 LLM 时启用 `demo-local` 确定性评分（payload 带 `demo: true`），有 Key 后真实分数覆盖；demo 模式每次运行都刷新合成信号时间戳，日报窗口不再过期。
- **待做**：ADMIN_TOKEN 首次运行自动生成；前端设置页 Key 桥接口；README 快速开始重写；Docker 镜像内置前端产物；P2 正文与六视图；P3 面板写操作。
- **收尾完成（2026-12-04）**：`ADMIN_TOKEN` 在 demo 模式首次启动自动生成到 `data/admin_token`（0600，API 日志打印）；`GET/POST /api/settings/model` 与 `POST /api/settings/model/test` 桥接设置页，配置写 `data/model.json`（0600、gitignore），`llm`/评分优先使用、`.env` 兜底；README 快速开始重写（Docker + 本地 + key 配置 + /app 入口）；Docker 增加 entrypoint，把预构建工作台播种进 site 卷，`docker-demo` 依赖 `web-app`。
- **当前阻塞已解除（2026-12-04）**：前端定稿后 `npm run build` 通过，`make web-app` 已重新构建并拷入 `site/app`；浏览器实测 `/app/` 渲染日报（热点、词云、评分榜 71 分）。
- **待做**：P2 正文抽取与六视图；P3 订阅/推送/信源面板写操作与投递记录；P4 用真实 key 跑 gold 校准并迭代 rubric。


- **P2 完成（2026-12-04）**：新增 app/reader（extract：安全抓取 → HTML 主体块 → Jina 兜底；view：构建 essay/paper/video/podcast/thread/hn/note 视图），schema v3 增 body/view_meta/extract_status/extracted_at，worker 增 extract_pending 步骤，新增 GET /api/signals/{id}/view，快照携带最近 7 天的阅读视图；Discovery One buildView 优先使用后端视图。demo 模式用摘要合成正文，video/podcast/thread/note 目前为元数据级。全量后端测试通过，浏览器实测阅读器渲染后端视图。
- **论文收录规则（2026-12-05）**：论文不再一刀切 0.9 先验——`app/papers.py` 用 arXiv API（主类别/录用 comment/journal_ref）与 OpenAlex（被引、venue、撤稿）算质量分（撤稿=0），相关性=0.3+0.7×质量，快照对论文用 0.55 门槛（首轮 120 → 76）；OpenAlex 仅作历史回填（新预印本未收录）；通用相关重算跳过 arXiv 行，worker 每日跑 `papers qualify`；论文页在作者下显示录用信息与被引数。参考：arxiv-sanity(-lite) 的预印本筛选、GSR 的 venue 分级、Good Papers 的评审式打分（未来可作 AI 评审层）。
- **全文导航规则（2026-12-05）**：阅读视图左上角统一提供可收缩「目录」（pill → 浮动章节面板，当前章节高亮、点击跳转后收起、会话内记忆开合），由视图 payload 的 `toc` 驱动；论文标题补上锚点 id，`toc` 由渲染块生成，任何新视图提供 `toc` 即自动获得导航。
- **摘要双语与插图尺寸（2026-12-05）**：论文 ABSTRACT 以中文译文为主、英文原文小字跟随（中英两种 arXiv 前缀均已清洗）；LaTeXML 的 li+p 重复段在视图构建时去重；图表按文档顺序穿插，图片尺寸收敛为 min(100%,560px)×min(420px,48vh)（essay 640/480），随视口与字号自适应。
- **公式排版（2026-12-05）**：前端接入 KaTeX——`eq` 块按显示公式渲染（LaTeXML 合并单元格按 `$…$` 拆分逐条显示），论文段落与表格单元格里的行内 `$…$` 就地排版，无法解析的片段回退为原始 LaTeX。RoBlock 实测 10 条显示公式 + 94 处行内公式完成排版。
- **论文结构化解析（2026-12-05）**：优先 arXiv LaTeXML HTML——标题层级、MathML 注解还原 LaTeX 公式（`eq` 块）、结构化表格、论文自带 PNG 插图；单次遍历按类型限额（h24/p40/eq14/table8/img12）避免公式挤占正文；PDF（pdfplumber+pypdfium2 矢量图裁剪）为兜底，abs 页最后。120 篇论文全部按 HTML 重建（RoBlock：24 标题/40 段/14 公式/8 表/11 图）。公式当前以 LaTeX 源码展示，后续可接 KaTeX 渲染或 Docling(MIT)/MinerU(Apache) 重模型后端。
- **论文 PDF 正文与列表对齐规则（2026-12-05）**：`app/reader/pdf.py` 将 arXiv abs 链接改写为 PDF（40MB 预算），pypdf 抽文本并做章节标题识别，丢弃重复页眉与数字为主的图表残留（≤40 块）；论文正文不再是摘要复制，正文保持英文（论文视图跳过正文翻译）。全量论文已回填并重建视图。列表行规则写入 `web/README.md`：元信息行两轨（左来源、右更新时间），`.meta` 改为 `minmax(0,1fr) auto` 网格 + 时间列 auto，未来不得自绘时间位置。
- **按平台的正文规则（2026-12-05）**：新增 `app/reader/platforms.py`——所有平台共用的清洗（HTML、arXiv Announce 前缀、「The post … appeared first on …」、阅读更多尾巴、作者/编辑署名）与平台策略（论文正文若只是摘要的重复则丢弃；作者不再用固定占位；论文只在真实 ai_points 时显示 AI 摘要）。规则位于采集→视图构建的公共路径，后续新条目自动生效；论文/arXiv 源在相关性重算中有 ≥0.9 先验。重建后快照 317 条（论文 120 条回归），RoBlock 摘要干净、正文 18 节保留。
- **相关性门控（2026-12-05）**：参考 AIHOT 的分级门槛——`app/relevance.py` 两段式：词表+实体预筛（标题权重翻倍）自动保留 AI 新闻、自动剔除普通商业/消费新闻，仅 0.15–0.6 的灰区交模型判 0–1；结果写 `signals.relevance`，快照只保留 ≥0.35（demo 种子下限 0.5）。`app.cli relevance` 可重算。修复了混合资讯源（如钛媒体）非 AI 条目混入看板的问题。
- **重复与受限页面（2026-12-05）**：平台/频道页签切换清空阅读器（不再回落到演示文章）；副标题仅在译名与原文不同时显示；essay 的 deck 改用 `analysis.summary_zh`（全量回填），AI 摘要框只在存在真实 ai_points 时出现，摘要页不再复述 deck；仅能拿到 feed 摘要的页面（如 Cloudflare 403 的 MarkTechPost）在 deck 下注明「抓取受限，以下为摘要」。
- **正文图片（2026-12-05）**：抽取器保留正文图片块（figure/懒加载 data-src/独立图片，跳过 icon/像素/data URI，单篇上限 12），essay 阅读视图以圆角 figure 懒加载渲染并带 no-referrer；不引入视觉模型，成本只有带宽。参考 Folo：`packages/readability` 抽取 + ProxiedImage/统一 referer 代理（v0.3.8）+ blurhash 占位；本项目当前直链不代理，后续如需反盗链再加本地 /api/media 缓存代理。列表时间戳加 margin-left:auto 兜底右对齐。
- **正文质量（2026-12-05）**：抽取器丢弃页面家具——class/id 命中 related/recommend/sidebar/footer 等容器、链接占比 >50% 的块、版权与引导语（未经授权转载/扫码关注等）；文章/公众号正文按新规则重抽重译并重建视图。前端兜底视图不再编造内容：无正文时只显示真实 deck/摘要，移除「背景/判断」等合成段落与合成分析/转录/点赞数；摘要为空时整块隐藏。AI 摘要单条上限 90 字并优先用中文摘要。
- **全量正文与阅读列空态（2026-12-05）**：562 条缺失正文全部补齐（文章类 8 路并发抓取、Jina 兜底限时；视频/播客/线程以自身摘要成块），统一机译（488 篇有译文）并重建 575 个视图；快照含 420 个真实视图（video 50 / podcast 11 / thread 102 / essay 137 / paper 120），均带源 logo。管线侧：非文章类不再抓页面、每日抽取上限 40→120。词云布局自动放大字号（全部词可放下的前提下放大到铺满），短译名不再缩成中间一小团。阅读列未选中真实条目时保持空白（移除「慢光」默认演示与各导航的自动选中）。
- **正文翻译与阅读器 logo（2026-12-05）**：翻译放在正文提取环节（生产时）——按段调用模型（候选遍历、中文段跳过），`text_zh` 与正文块一起入库，阅读时零点击；阅读器顶栏提供「对照 / 译文 / 原文」切换（默认对照 = 中文段 + 下方原文），选择按浏览器记忆。词云术语同样机译并落 `data/keyword_zh.json` 缓存（一次一个词）。阅读器 byline、线程/视频作者头像、设置页 Anthropic/OpenAI/Gemini/DeepSeek 提供商图标全部换成真实 logo 的白色圆角方框；arXiv cs.AI 归入论文（库与种子同步）。
- **事件级日报与双语标题（2026-12-05）**：日报榜以事件为主体——两级合并（同 URL / 标题相似度 0.55 / 跨语言「数字型号词 + 长实体词」规则，再交模型归组并严格校验覆盖，失败回退廉价簇），热点固定前五；打标提示词产出 `title_zh` 并遍历模型候选，存量 895 条标题已回填（466 条机译、中文原样保留）；快照对缓存视图叠加当前译名，阅读器标题改为中文主标题 + 英文原文副标题（修复空串使 `??` 不回退导致的无标题）。头像瓦片统一白色圆角方框底板，深浅色主题下黑底/黑字 logo 均可读。
- **真实采集与六平台阅读器（2026-12-05）**：六个平台（网页/公众号/论文/视频/播客/X；HN 与小红书暂无订阅源）完成真实采集：RSS 直连 + YouTube/X API（本地转发代理 + 部署凭证），共 895 条；LLM 打标 100 条、双评分 60 条，频道重算、日报按真实条目重建，20 条合成 demo 信号移除。阅读器按平台吃真实正文：文章/公众号抽取正文，论文分节，X 显示原帖文本；视频/播客视图新增「简介/节目简介」块（来自描述与 show notes），位于 AI 摘要之前。
- **源头像（2026-12-04）**：信源头像落到 `web/public/logos/sources/<source_id>.<ext>`（来自 AI-Signal prod 的 `source_image_assets`，缺的抓站点 favicon 补全），路径写入 `sources.config.logo` 并固化进两份 seeds；快照在信源行、文章卡片与日报评分榜 pill 三处携带 `logo`，无图时前端回退首字母。推送页三个渠道 Logo 改相对路径（原先绝对 `/logos/…` 在 `/app/` 下 404）。
- **P3 完成（2026-12-04）**：订阅开关服务端化——信源走 `sources.enabled`（含按平台批量）、频道走 `channels.status`（暂停保留成员关系），`GET /api/subscriptions` + 写端点（需 ADMIN_TOKEN）；投递面板落地 `delivery_config` / `delivery_logs`（密钥写入后脱敏回显、空值保留旧密钥），`GET /api/delivery`、`GET /api/delivery/logs`、`POST /api/delivery/{channel}/config|test`、`POST /api/delivery/push`；渠道配置生效：飞书读 App ID/Secret/chat_id、钉钉支持加签、Webhook 支持 Bearer Token；快照 `delivery` 改读库（脱敏）并带最近一次发送结果；API 应用在同源挂载站点（`/app/` 可直接写 `/api`，无需代理）；前端 PushBoard 接真实读写（管理令牌存 localStorage、行内编辑、发送测试、日志条带），订阅/信源开关接写端点（静态构建下仍为本地演示）。
- **P3 收尾（2026-12-04）**：`GET /api/skill/manifest` 落地（与快照共用 `skill_manifest()`，含 scopes/tools/http 路由）；设置页接服务端桥——展示服务端已配置的模型（密钥掩码）、「保存到服务端」写 `data/model.json`（demo 密钥不回传）、默认提供商测试走真实 `/api/settings/model/test`；README 与 compose 注明写操作用 API 端口（`<api>/app/`），`:8000` 为只读视图。
- **手动分类（2026-12-04）**：信源平台分类可手动指定——写入 `sources.config.platform`（快照 `_platform` 优先读取），API `POST /api/sources/{id}/platform`，`/api/sources` 附带 `platform / platform_auto / platform_override`；CLI `sources platform [--set ID=CAT] [--clear ID]`；工作台「订阅」页曾加「手动分类」表（逐行按钮、即时保存并重排平台流；缺令牌时面板内补令牌并自动重试刚才的点击）。**复核完成后（同日）**：人工标注的 25 个分类（11 公众号 / 9 播客 / 5 论文）已固化进 `seeds/sources.full.json`，全新播种与线上库 113/113 一致；工作台表按用户要求移除，API 与 CLI 保留作后续修正入口。
- **本机写操作免令牌（2026-12-04）**：demo 模式且请求来自回环地址（127.0.0.1/::1）时写接口直接放行；自动生成的管理令牌只约束 Docker（经网桥，来源非回环）、局域网与正式部署。显式配置的 `ADMIN_TOKEN` 仍然全局强制；前端令牌输入保留为远端场景的后备。
- **前端入库（2026-12-04）**：工作台前端源码 vendor 进 `web/`（React 19 + Vite 8，含 package-lock；node_modules/dist 由 `web/.gitignore` 排除），`make web-app` 默认从 `web/` 构建并在缺依赖时先 `npm ci`；README 补前端开发模式（vite 代理 `/api` → :8080、`/data` → :8000）。
- **待做（P4 与发布前）**：用真实 key 跑 gold 校准并迭代 rubric；本地定时推送需要调度方案（当前时间选择器只是本机偏好）。
