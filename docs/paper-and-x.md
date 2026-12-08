# 论文与 X 的筛选规则

两类内容噪声来源不同，各自有独立的门。规则参考 AI-Signal 的线上实现做了本地化。

## 论文（arXiv）

`app/papers.py` 在每轮管线里对 30 天窗口的 arXiv 条目重新打分。

### 信号分（本地，零外网）

基准 50 分，`signal_score()`：

| 加减项 | 分值 |
| --- | --- |
| 代码链接（github/gitlab/huggingface/*.github.io） | +15 |
| 摘要 ≥800 字 / <200 字 | +5 / −10 |
| state-of-the-art、SOTA | +12 |
| benchmark、leaderboard | +8 |
| open-source、released code/weights | +10 |
| foundation model、LLM、multimodal、agentic | +8 |
| reasoning、planning、tool-use、RLHF、DPO、GRPO、MoE | +8 |
| outperform、surpass、beats | +6 |
| 顶会名（NeurIPS/ICLR/ICML/ACL/CVPR…） | +15 |
| 讲义、作业、课程项目 | −45 |
| position paper、extended abstract、preliminary | −10 |

### 硬门（任一命中即排除）

1. OpenAlex 标记撤稿（`use_openalex` 开启时）；
2. 标题命中课件/作业/撤稿词（`TITLE_EXCLUDE`）；
3. 信号分低于 `PAPERS_MIN_SIGNAL`（默认 55，与生产环境一致）；
4. 质量分低于 60。

`ARXIV_REQUIRE_HEAT` 默认关闭：绝大多数新预印本还没有 Hugging Face 页面，
"没有 upvotes"是社区维度未知而不是社区分为 0；质量分按生产环境的做法，在
缺少社区数据时只用 venue 与 signal 两维归一化。需要更严格的部署可以显式开启
该开关，此时未录用且无 HF upvotes 的预印本会被直接挡掉。

### 质量分

```
venue     白名单录用 = 100；有 journal_ref / OpenAlex venue = 60；无录用 = 20
community 0.6·log(upvotes, cap 500)，0-100
quality   0.40·venue + 0.35·signal + 0.25·community
          （无社区数据时按 0.40/0.35 两维归一）
```

最终 `relevance = 0.3 + 0.7·quality/100`，快照论文门槛 0.55。

### 每日 arXiv 截断

通过硬门的 arXiv 条目按**发布日**分组，每组按质量分保留前 `ARXIV_MAX_PER_DAY`
（默认 10）条，其余标记 `daily_cap` 排除，避免低质新预印本占满当日版面。

## X（白名单账号）

`app/social.py` 在采集入库前执行。

### 硬过滤（命中即丢）

| 规则 | 细节 |
| --- | --- |
| 短帖 | 去掉链接与 @ 后的正文 < `X_MIN_CHARS`（默认 30 字），且无链接、无数字 |
| 噪声帖 | 含 giveaway/招聘/报名/抽奖/空投/求转发等，且没有任何事件词 |
| 转发 / 回复 | 采集层已通过 X API 的 `exclude=retweets,replies` 过滤 |

### 排序分（只用于配额排序）

`score_item()`：账号层级 P0 20 / P1 12 / 其他 6；意图（事件词 25 / 技术词 18 / 其他 8）；
证据（链接 +8、数字 +6），上限 100。

### 账号配额

每个账号每轮保留得分最高的 `X_DAILY_CAP_P0`（默认 5，P1 见 `X_DAILY_CAP` 默认 2）条；
源配置里的 `daily_cap` 可覆盖。

## 环境变量

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `PAPERS_MIN_SIGNAL` | 55 | arXiv 信号分硬门 |
| `ARXIV_REQUIRE_HEAT` | 0 | 开启后未录用预印本必须有 HF upvotes |
| `ARXIV_MAX_PER_DAY` | 10 | 每天保留的 arXiv 条数 |
| `X_MIN_CHARS` | 30 | X 短帖门槛（去链接后） |
| `X_DAILY_CAP_P0` / `X_DAILY_CAP` | 5 / 2 | 每账号每轮条数上限 |
