# 飞书卡片（可选）

Discovery Lite 可以把每日摘要推送到飞书群。它是**可选适配器**：不配置就不启用，
不影响站点、API、MCP。

## 1. 自助配置（无法完全自动化）

1. 打开[飞书开放平台](https://open.feishu.cn/)，创建**企业自建应用**。
2. 在「添加应用能力」中启用**机器人**。
3. 在「权限管理」中开通发消息所需权限（通常为 `im:message` /
   `im:message:send_as_bot`；以平台当前文案为准）。
4. 在「凭证与基础信息」复制 `App ID` 与 `App Secret`。
5. 把机器人拉进目标群（群设置 → 群机器人 → 添加）。
6. 获取群的 `chat_id`：
   - 群设置里通常能看到；
   - 或用 `GET /open-apis/im/v1/chats`（需要相应权限）。
7. 写入 `.env`：

```ini
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=xxx
FEISHU_CHAT_ID=oc_xxx
```

8. 验证：

```bash
python -m app.cli doctor --network
python -m app.cli feishu --dry-run    # 只打印卡片 JSON，不发送
python -m app.cli feishu             # 真正发送
```

worker 检测到三项配置齐全时，会在每次出刊后自动发送；发送失败只记录日志，不影响出刊。

## 2. 卡片内容

- 标题：`Discovery Lite 日报 · YYYY-MM-DD`
- 最多 6 条：标题（链接到原文）、来源、时间、90 字以内摘要
- 页脚注明“只含标题、摘要与原文链接”
- 不发送全文、图片、附件
- 没有信号时发送一条“这个时间窗内没有匹配的信号”

实现见 `app/delivery/feishu.py`；卡片为 `interactive` 消息，`wide_screen_mode`。

## 3. 跨租户限制（必须了解）

- 自建应用的发消息权限通常**仅限本租户**。
- 外部群、外部联系人需要管理员开启能力，并逐个建立关系；本项目不自动处理。
- 不能把公开注册用户直接拉进群。
- 群卡片无法识别点击人，因此个人行为统计不可用（Lite 本来也不做用户体系）。

如果你的使用场景是“给外部客户发日报”，飞书群大概率不是合适渠道；考虑邮件、RSS 或
Webhook。

## 4. 演示群政策（若你运营公开 Demo 群）

- 群名明确标注 **Demo**；
- 只发标题 + 摘要 + 链接，不发全文与图片；
- 成员可随时退出，不收集个人信息；
- 规模设上限；
- 内容以公开、可链接来源为主；
- 收到来源方异议时，及时停止推送并移除相关条目。

## 5. 替代渠道

飞书不是唯一选择。日报是标准 Markdown/HTML，可以：

- 用 cron + `curl` 推企业微信/钉钉/Slack/Discord Webhook；
- 订阅生成的 `site/feed.xml`；
- 用邮件网关发送 `site/briefs/*.md`；
- 通过 REST `/api/briefs/latest` 让内部机器人取数。

我们刻意不把交付层绑死在飞书上。

## 6. 常见问题

| 现象 | 处理 |
| --- | --- |
| `Feishu token error: 10014` | App Secret 错误或应用未启用 |
| `Feishu send error: 230002` | 机器人不在目标群，或 chat_id 错误 |
| 权限不足 | 检查应用权限是否已发布并通过管理员审核 |
| 外部群收不到 | 跨租户限制；需要管理员开启外部能力 |
| `doctor --network` 通过但发送失败 | token 正常不代表有发消息权限；看返回 code |
