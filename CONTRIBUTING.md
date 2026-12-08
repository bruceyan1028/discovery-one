# Contributing

感谢你考虑贡献。这个项目的范围很克制：**治理层 + 接入层**。提交前请先确认改动属于这个范围。

## 开发环境

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/ruff check app tests
```

测试必须完全离线，不依赖真实网络、模型端点或飞书。需要外部服务时用 monkeypatch 或 fixture。

## 提交前检查

- [ ] `pytest` 全部通过。
- [ ] `ruff check app tests` 无错误。
- [ ] 新行为有测试；安全相关改动必须有针对性测试。
- [ ] 没有提交 `.env`、数据库、生成站点、密钥、真实用户数据。
- [ ] 文档与代码一致（README / docs）。
- [ ] 没有引入不必要的运行时依赖。

## 范围约定

**欢迎**：

- 新的公开源类型（附条款说明与离线测试）。
- 频道规则类型、评测工具、文档。
- SSRF/抓取安全加固（附攻击场景测试）。
- MCP 工具的可读性、分页、错误处理。
- 站点可访问性、移动端、无 JS 前提下的改进。

**需要先讨论**：

- 新的运行时依赖。
- 数据库 schema 变更（当前没有迁移框架）。
- 账号、登录、评论、收藏等用户体系。
- 任何抓取封闭平台（小红书/公众号/X）的实现。
- 任何“自动绕过登录/验证码/反爬”的改动——默认拒绝。

**明确不做**：阅读器、发现流、论坛、公开新闻服务、内容转存、排行榜。

## 添加示例源

1. 确认来源公开、无需登录、无付费墙。
2. 核对 robots.txt 与条款，能长期稳定访问。
3. 加到 `seeds/sources.demo.json`，`license` 写 `terms-review-required` 或明确的许可。
4. 在 PR 描述里写：来源、条款链接、抓取频率、只保存哪些字段。
5. 如果无法确认条款，不要提交。

## 安全相关改动

`app/fetch.py`、`app/onboarding/`、`app/api.py` 的鉴权与路由属于安全敏感区域。改动需要：

- 说明威胁模型与失败场景；
- 增加或更新 `tests/test_ssrf.py` / `test_onboarding.py` / `test_api.py`；
- 不降低现有校验强度（协议、端口、IP、重定向、大小、超时）。

## 提交信息

使用祈使句、说明“做了什么、为什么”：

```text
fix(onboarding): re-validate every redirect hop

The first version only checked the initial URL. A public host could redirect
to 127.0.0.1; now each Location is validated and pinned before connecting.
```

## Pull Request

- 一个 PR 做一件事。
- 描述里写：动机、行为变化、测试方式、风险。
- 涉及界面的改动附截图（本地 `make demo && make web`）。
- 涉及源/频道的改动附评测或样例输出。

## 行为准则

参与本项目即表示同意遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
