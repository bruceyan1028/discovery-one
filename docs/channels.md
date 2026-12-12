# 频道：规则语义与调优

频道回答一个问题：**这条信息对某条业务线是否重要？** 每条频道归属都带
`matchedVia`，可以解释“为什么它在里面”。

## 1. 数据模型

| 表 | 作用 |
| --- | --- |
| `channels` | 频道定义、状态、地区池、描述 |
| `channel_sources` | 专有源挂载（整源纳入） |
| `channel_rules` | 纳入 / 排除规则，`conditions` 为 JSON |
| `channel_entries` | 物化的归属结果，含 `matched_via` |

一次重算（`python -m app.cli channels` 或 worker 每次跑）会先清空 `channel_entries`，
再用当前规则重新计算。规则改完后必须重算才生效。

## 2. 语义

1. **排除规则优先**：任何排除规则命中，条目就不进该频道，专有源也一样。
2. **专有源 ∪ 纳入规则**：专有源条目直接进入它挂载的频道；共享池条目命中任一纳入规则即进入。
   专有源只服务其挂载的业务线，不会经由其他频道的共享规则串台。
3. **纳入规则之间是“或”**；同一条规则内的多个条件是“且”。
4. **闸门（requireInclude）**：排除规则携带 `requireInclude` 时，它针对 `sourceIds`
   （未写则默认该频道的专有源）充当闸门——条目必须命中至少一个 `requireInclude`
   条件才可能进入。用于把“综合媒体整源挂载”收窄到带地区/主题信息的条目。
5. **频道地区池**：`channels.regions` 非空时，经规则进入的条目必须至少命中一个地区；
   专有源条目绕过这一层。地区由词表 `seeds/region_aliases.json` 从标题/摘要识别。

## 3. 条件类型

```json
{"type": "keyword",     "any": ["诉讼", "lawsuit"]}
{"type": "keywordAll",  "all": ["Harvey", "NVIDIA"]}
{"type": "keywordTitle","any": ["监管"]}
{"type": "entity",      "any": ["openai", "harvey"]}
{"type": "topic",       "any": ["agents", "models"]}
{"type": "region",      "any": ["us", "eu", "cn"]}
{"type": "sourceTier",  "any": ["official", "government"]}
{"type": "sourceId",    "any": ["eu-ai-act-news"]}
```

| 类型 | 匹配对象 |
| --- | --- |
| `keyword` | 标题 + 摘要（拉丁词按词边界，中文按子串） |
| `keywordAll` | 同上，但所有词都必须出现 |
| `keywordTitle` | 只看标题，避免摘要里的顺带提及造成噪音 |
| `entity` | taxonomy 实体 id，或正文中的实体名 |
| `topic` | taxonomy 主题 id |
| `region` | 识别出的地区代码 |
| `sourceTier` / `sourceId` | 来源层级 / 来源 id |

`topic` 与 `entity` 依赖打标结果，所以频道重算必须在 `analyze` 之后。`keyword` 不依赖打标。

## 4. 示例频道

### 4.1 法律与合规

```json
{
  "channel_id": "legal",
  "name": "AI 法律与合规",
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
      "conditions": {
        "type": "keyword",
        "any": ["诉讼", "立法", "监管", "版权", "lawsuit", "regulation", "copyright"]
      }
    },
    {
      "rule_id": "legal-noise",
      "name": "排除币圈与促销",
      "mode": "exclude",
      "priority": 1,
      "conditions": {"type": "keyword", "any": ["crypto token", "giveaway"]}
    }
  ]
}
```

### 4.2 综合媒体闸门

```json
{
  "rule_id": "country-media-gate",
  "name": "综合媒体必须带地区",
  "mode": "exclude",
  "priority": 5,
  "sourceIds": ["the-verge-ai", "techcrunch-ai"],
  "requireInclude": [
    {"type": "region", "any": ["us", "eu", "cn", "uk", "jp", "kr", "sg"]}
  ]
}
```

含义：这两个媒体源只保留带明确地区词条的条目。没有命中地区的条目被闸门挡掉。

### 4.3 多条件 AND

```json
{
  "rule_id": "country-policy",
  "mode": "include",
  "conditions": [
    {"type": "region", "any": ["us", "eu", "cn"]},
    {"type": "topic", "any": ["regulation", "models", "infra"]}
  ]
}
```

地区与主题都命中才进入。

## 5. matchedVia

归属结果示例：

```json
[
  {"kind": "dedicated", "sourceId": "eu-ai-act-news"},
  {"kind": "rule", "ruleId": "country-policy", "ruleName": "地区 + 治理/模型/算力主题",
   "details": [{"type": "region", "hits": ["eu"]}, {"type": "topic", "hits": ["models"]}]}
]
```

API（`GET /api/signals/{id}`）、站点条目页和 MCP 输出都会带这个字段。

## 6. 评测

`scripts/eval-channels.py` 用人工标注计算 precision / recall / 噪音率。

先导出待标注模板：

```bash
python scripts/eval-channels.py --dump > labels.todo.json
```

标注文件（两种格式均可）：

```json
{
  "labels": {
    "demo-001": ["agents", "legal"],
    "demo-002": [],
    "demo-003": ["legal", "country"]
  }
}
```

运行：

```bash
python scripts/eval-channels.py --labels labels.json
python scripts/eval-channels.py --labels labels.json --json
```

输出每个频道的 TP/FP/FN、P/R/F1 与 micro 指标。评测口径公开、可复现；建议每次改规则
都保留一份标注与结果。

## 7. 调优建议

- 先加排除规则，再加纳入规则：噪音通常来自少数高频模板词。
- 宽泛词（`AI`、`模型`）不要单独做纳入条件，和 entity/topic 组合。
- 对整源挂载的媒体，优先用 `requireInclude` 闸门，而不是把整源拆成关键词。
- 用 `keywordTitle` 做地区类条件，摘要里顺带提到的国家会污染结果。
- 每次调整后跑 `analyze → channels → brief`，看“其他信号”板块是否在变大。

## 8. 编辑频道

频道规则存放在频道种子文件（`seeds/channels*.json`）中。每个频道包含名称、描述、状态、地区闸门和专有源；规则支持 include / exclude、优先级、条件类型（keyword / keywordAll / keywordTitle / topic / entity / region / sourceTier / sourceId），以及高级字段 `sourceIds` 与 `requireInclude`。

工作台的频道页可以查看归属并预览命中原因；预览是 `app/channels/engine.py` 的近似实现，用于快速迭代，最终归属以本地引擎为准。修改后替换 `CHANNELS_FILE` 指向的文件并运行：

```bash
python -m app.cli seed
make channels
```

## 4. 当前频道与规则

| 频道 | 收录规则 | 排除规则 |
| --- | --- | --- |
| 黄仁勋 (`jensen`) | 标题提及黄仁勋 / Jensen Huang；官方 X 账号 `x-jensenhuang` 为专有源 | 招聘与课程广告 |
| DeepSeek (`deepseek`) | 标题提及 DeepSeek / 深度求索 | 招聘与课程广告 |
| AI 法律与合规 (`legal`) | 标题同时命中法律词（诉讼/立法/监管/版权…）与 AI 语境；法务 AI 厂商；专有源须是 AI 议题（闸门） | 币圈与促销 |
| 国别 AI 政策 (`country`) | 地区池（us/eu/cn/uk/jp/kr/sg/in/de/fr）**且** 标题含政策词 **且** 标题含 AI 语境 | — |
| 产品化及应用 (`agents`) | 标题同时命中产品动作（发布/上线/开源/agent/智能体/workflow…）与 AI 语境 | 招聘与课程广告 |
| 具身智能 (`embodied`) | 话题 `embodied` **且** 标题含 robotics/robot/humanoid/vla/具身/机器人 等词 | 招聘与课程广告 |
| 创业融资动向 (`funding`) | 标题同时命中融资/轮次/IPO/收购/估值 等词与 AI 语境 | 空投与促销 |
| AI 生物医药 (`health`) | 标题同时命中 drug discovery/clinical/biotech/药物研发/临床 等词与 AI 语境 | 招聘与课程广告 |

`keywordTitle` 只看标题，避免论文摘要里的 `raises`、`questions` 之类误命中；
条件类型在引擎里按小写比较（`keywordTitle`、`keywordAll` 均可照常书写）。
新增频道时同时更新 `seeds/channels.demo.json` 与 `seeds/channels.full.json`，
再执行 `make seed`（或 `python -m app.cli seed --no-signals`）与 `python -m app.cli channels`。

频道的 `sort_order` 越小越靠前（未填默认 100）；`jensen` 与 `deepseek` 为 0/1，
因此排在所有频道最前面。`status` 为 `active` 即默认订阅，`paused` 表示取消订阅
（默认不订阅 `legal` 与 `country`，可在订阅页随时开启；暂停期间仍保留已有归属）。

## 6. 专有源与公共池分离

专有源（`channel_sources` 挂载）只服务某一业务线，**不进公共日报和平台聚合**：

- 快照里每条文章带 `dedicated`（所属频道 id 列表）；平台页签只展示 `dedicated` 为空的条目，
  频道页仍按 `items` 展示它们的全部归属。
- 日报（`build_brief`）的频道区块与「其他信号」、每日看板的热点/关键词/评分榜都会跳过专有源。
- 专有源条目**绕过 AI 相关性门槛**进入快照，去留完全由频道自己的规则决定——所以每个挂载
  专有源的频道都应有「专有源闸门」排除规则：

```json
{
  "rule_id": "country-dedicated-gate", "mode": "exclude", "priority": 2,
  "sourceIds": ["astanatimes-com-feed"],
  "requireInclude": [
    {"type": "keyword", "any": ["AI", "人工智能", "算力", "芯片", "数字政策"]},
    {"type": "topic", "any": ["chips-compute", "policy-regulation"]}
  ],
  "conditions": null
}
```

`requireInclude` 未写 `sourceIds` 时默认作用于该频道的全部专有源：条目必须命中至少一个
条件才可能进入。`country-dedicated-gate` 用 `sourceIds` 只约束 The Astana Times 这类综合
媒体，水利新闻这类与 AI 无关的条目因此只留在采集层，不会污染频道；NITDA 这类机构源的
政策发布则整源进入频道。`seeds/channels.full.json` 里 `legal-dedicated-gate`、
`country-dedicated-gate` 即此用法。
