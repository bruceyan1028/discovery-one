# 信号源接入 Agent

给一个 URL，探测、校验、生成候选配置、试跑、等你确认，再保存。整个流程只处理**公开**页面。

## 1. 流程

```text
输入 URL
  → 协议 / 凭据 / 端口校验（SSRF 第一层）
  → DNS 解析并校验所有 IP 均为公网（第二层）
  → 连接固定到已验证 IP；TLS SNI 仍用原域名（防 DNS 重绑定）
  → robots.txt 检查（按我们的 User-Agent）
  → 抓取页面（大小 / 超时 / 跳转上限）
  → 识别：RSS/Atom、公开 JSON 列表、CSS 描述的 HTML 列表、sitemap
  → 生成候选 + 最多 5 条样例
  → 用户试跑（真实采集器，最多 N 条，不写库）
  → 用户确认条款 → 保存为 disabled 源
  → 用户启用 → 进入调度
```

## 2. 支持范围

| 支持 | 不支持 |
| --- | --- |
| RSS / Atom | 登录后内容 |
| 公开 JSON API | 付费墙 |
| 静态 HTML 列表（可写选择器） | 验证码 / 签名 / 反爬 |
| sitemap.xml / sitemap index | 需要代理的站点 |
| 有明确条款的公开页面 | 小红书 / 公众号 / X 等封闭平台 |
| 服务器渲染的页面 | 纯 JS 渲染页面 |

无法支持时会明确返回原因，不会尝试绕过。

## 3. 安全控制（代码位置：`app/fetch.py`）

- 仅 `http` / `https`；默认端口只允许 80 / 443（`FETCH_ALLOWED_PORTS`）。
- 拒绝 URL 内嵌用户名密码。
- 拒绝 `localhost`、`*.local`、云元数据域名、IPv6 zone id。
- DNS 一次解析，**所有**结果都必须是公网地址；任一私网/回环/链路本地/保留地址即拒绝。
- 连接固定到已验证 IP，避免二次解析造成 DNS 重绑定；HTTPS 用原域名做 SNI 与证书校验。
- 每一跳重定向都重新做上述校验。
- 响应上限（默认 2 MiB）、超时（默认 15s）、最多 4 跳；不请求压缩。
- 不执行 JS、不提交表单、不携带 Cookie、不绕过登录/验证码。
- 写接口默认关闭；只有设置 `ADMIN_TOKEN` 才可用。
- robots.txt 不只用于探测：保存与**每次采集**都会再次检查，被禁止的源无法启用。

测试覆盖：`tests/test_ssrf.py`（私网、回环、元数据、重定向、大小限制）、
`tests/test_robots.py`、`tests/test_onboarding.py`。

## 4. CLI 用法

```bash
export ADMIN_TOKEN=...   # CLI 的 onboard 不需要 token，但 API 需要

# 1. 探测，查看候选
python -m app.cli onboard https://example.com/news

# 2. 试跑候选 0（不写库）
python -m app.cli onboard https://example.com/news --trial 0

# 3. 确认条款后保存（默认 disabled）
python -m app.cli onboard https://example.com/news --save 0 --confirm-license

# 4. 查看候选的 JSON 全量输出
python -m app.cli onboard https://example.com/news --json
```

保存后源默认 `enabled=0`。确认试跑内容没问题后：

```bash
python -m app.cli onboard https://example.com/news --save 0 --confirm-license --enable
# 或者直接改库
```

## 5. API 用法

三个接口都需要 `Authorization: Bearer $ADMIN_TOKEN`。

```bash
# 探测
curl -X POST http://localhost:8080/api/onboarding/probe \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/news"}'

# 试跑（把上一步的某个 candidate 原样传回）
curl -X POST http://localhost:8080/api/onboarding/trial \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"candidate":{...}}'

# 保存
curl -X POST http://localhost:8080/api/onboarding/sources \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"candidate":{...},"name":"Example News","confirm_license":true,"enabled":false}'
```

响应里的 `warnings`、`candidates[].notes`、`license_hint` 都要看。`license_hint` 只是
页面上发现的许可链接或文本，不代表已核实。

## 6. 人工确认清单

- [ ] 试跑的前几条标题/摘要/链接是否确实来自目标站点？
- [ ] 链接是否指向原文，而不是站内跳转或广告？
- [ ] 站点条款是否允许聚合/引用标题与摘要？
- [ ] robots.txt 是否允许该路径？
- [ ] 是否需要署名、保留特定链接或限制频率？
- [ ] 是否只保存标题+摘要+链接（本项目不会抓正文）？

不满足就不要启用。`confirm_license=true` 是你在承担这个判断。

## 7. 已知限制

- HTML 列表选择器是启发式推断，站点改版会失效；需要重新探测或手写配置。
- 探测本身不处理 JS 渲染页面；这类站点可改走 Jina Reader（`JINA_API_KEY`）或浏览器渲染（`browser` extra + Chromium），但仍需遵守 robots.txt。
- 探测会发起多次请求（主页面、robots、常见 feed 路径、sitemap），对目标站点应保持
  低频；不要把它做成批量爬取工具。
- 保存时只校验 URL，不会自动验证配置能跑通；所以默认 disabled，必须试跑。
- 没有内置的删除/下架自动化；收到来源方要求时，手动禁用源并删除对应条目。

## 8. 源管理与工作台

源管理通过接入 Agent 与种子文件完成：

- 管理已有源：`python -m app.cli sources apply <file>`（`--dry-run` / `--prune` / `--keep-enabled`）；
- 新增源：`python -m app.cli onboard <url>`，先用 `--trial N` 试跑，再 `--save N --confirm-license`；
- 依赖提示示例：
  - X → `X_BEARER_TOKEN`；替代：Grok Bot 常驻服务转发，或手动录入。
  - YouTube → `YOUTUBE_API_KEY`；已知 `channel_id` 时改用频道 RSS，无需 key。
  - Jina → `JINA_API_KEY`（匿名限流）；替代：浏览器渲染。
  - browser → `pip install -e ".[browser]"` + `playwright install chromium`；替代：Jina。
  - 403 / Cloudflare / 网络超时 → Jina、浏览器或代理；Lite 不内置绕过方案。

工具不会替用户申请凭证，也不会尝试绕过登录、验证码或 robots.txt。
