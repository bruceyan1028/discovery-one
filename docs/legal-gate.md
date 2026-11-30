# 发布前法律与治理门槛

> 这不是法律意见。代码归属、品牌、许可、演示群运营需要公司法务确认。
> 在下列事项完成前，不要把仓库推送到公开地址、不要发布到包索引、不要运营公开演示群。

## 1. 代码归属书面授权

- [ ] 确认本项目代码的著作权归属（职务作品 / 公司资产 / 个人作品）。
- [ ] 拿到**书面**授权：允许以开源许可证发布、允许修改与再分发、明确范围。
- [ ] 若代码由多人完成，确认每位贡献者的授权。
- [ ] 确认没有把第三方专有代码、内部 SDK、未公开协议带进仓库。

在授权完成前，本仓库只能作为**内部评估**使用。

## 2. 品牌与主体隔离

- [ ] 选定独立项目名，不与公司产品名混淆。
- [ ] 商标不在 MIT 许可范围内（见 `NOTICE`）。
- [ ] Logo、域名、演示群主体明确归属。
- [ ] README 不暗示公司背书；演示站页脚说明项目性质。
- [ ] 不把公司内部域名、CodeHub/CNAP 清单、员工名单写进仓库。

## 3. 密钥与历史

- [ ] 全量扫描当前工作树与 git 历史：

```bash
gitleaks detect --source . -v
# 或
trufflehog filesystem . --only-verified
```

- [ ] 轮换所有曾出现过的凭据（即使已删除）。
- [ ] 确认 `.env`、数据库、站点快照、日志未入库。
- [ ] 新仓库**单次提交、不携带旧历史**；不要从生产仓库 fork。
- [ ] CI 中加入 secret scan。

## 4. 真实信源与内容

> 当前仓库额外包含 `seeds/sources.full.json` / `channels.full.json` / `data.full.json`，
> 用于 113 个信源的完整本地演示，其中含真实站点 URL。**转 public 前必须逐项复核并完成本节，
> 否则先删除这三个文件或继续让仓库保持 private。**

- [ ] 仓库内只有已复核的示例源；`seeds/*.full.json` 中的 113 个真实 URL 已逐个核对条款与 robots.txt。
- [ ] 示例源逐个核对条款与 robots.txt。
- [ ] 只保存标题、短摘要、链接；不转存图片/全文/PDF。
- [ ] 示例数据为合成内容，明确标注。
- [ ] 有通知—删除（notice & takedown）入口与处理流程。
- [ ] 明确声明：开源不等于获得内容授权，部署者自负合规责任。

## 5. 飞书与演示群

- [ ] 飞书自建应用属于独立主体，不与公司租户混用。
- [ ] 跨租户能力（如需要）已实测，并写入文档。
- [ ] 演示群名称标注 Demo，只发标题+摘要+链接，可随时退出。
- [ ] 不收集成员个人信息；规模设上限。
- [ ] 飞书不是唯一交付渠道（Webhook / RSS / 邮件 / Slack 等替代）。

## 6. 许可证与仓库文件

- [ ] 选择 MIT 或 Apache-2.0；如需专利授权选 Apache-2.0。
- [ ] `LICENSE`、`NOTICE`、`SECURITY.md`、`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md` 齐全。
- [ ] Issue / PR 模板、CI（测试、lint、secret scan、依赖许可扫描）。
- [ ] README 写清“不做什么”和“示例数据仅供演示”。
- [ ] SemVer 与支持边界：只保证示例源与主流程；不承诺同步上游。

## 7. 发布检查清单

```bash
# 1. 测试与静态检查
uv run --extra dev pytest
uv run --extra dev ruff check app tests

# 2. 密钥扫描（全历史）
gitleaks detect --source . -v

# 3. 依赖许可（示例，按团队工具替换）
pip-licenses --format=csv --with-urls > licenses.csv

# 4. 确认没有内部标识
grep -rniE 'corp|internal|codehub|cnap|obs|feishu_tenant|@company' --exclude-dir=.git --exclude-dir=.venv .

# 5. 从干净目录跑一次 demo
rm -rf /tmp/dl-clean && git clone . /tmp/dl-clean && cd /tmp/dl-clean
python3.13 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli doctor
```

## 8. 评审问题

1. 代码归属授权是否拿到？范围是否覆盖开源发布？
2. 示例源是否逐个核对条款？负责人是谁？
3. SSRF 测试是否覆盖私网、重定向、DNS 重绑定、云元数据？
4. 飞书跨租户是否用两个租户实测？
5. 演示群的主体、品牌、内容政策是否确定？
6. 是否有撤回/删除请求的处理人与 SLA？

未通过以上门槛时，本仓库保持私有。
