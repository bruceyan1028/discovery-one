"""Environment self-check: ``python -m app.cli doctor``.

The default run is offline. ``--network`` adds model-endpoint and Feishu token
checks. Every failure includes a suggested fix.
"""

from __future__ import annotations

import os
import shutil
import socket
import sys
import urllib.request
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .config import ROOT, Settings
from .db import Database
from .fetch import FetchError, safe_get, validate_url
from .robots import is_allowed_url
from .schedule import CronError, next_run

PASS, WARN, FAIL = "pass", "warn", "fail"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _port_in_use(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        sock.close()


def _check_llm(settings: Settings, network: bool) -> Check:
    if not settings.llm_enabled:
        return Check("llm", WARN, "未配置模型端点，使用纯规则打标", "填写 LLM_BASE_URL / LLM_MODEL 后重跑")
    if not network:
        return Check("llm", PASS, f"已配置 {settings.llm_base_url} ({settings.llm_model})；未联网测试", "加 --network 实测")
    request = urllib.request.Request(
        f"{settings.llm_base_url}/models",
        headers={"Authorization": f"Bearer {settings.llm_api_key}" if settings.llm_api_key else ""},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status = response.status
        return Check("llm", PASS if status < 400 else FAIL, f"模型端点 HTTP {status}")
    except Exception as exc:
        return Check("llm", FAIL, f"模型端点不可达：{exc}", "检查 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL")


def _check_feishu(settings: Settings, network: bool) -> Check:
    if not settings.feishu_enabled:
        return Check("feishu", WARN, "未配置飞书（可选）", "需要时填写 FEISHU_APP_ID / SECRET / CHAT_ID，见 docs/feishu.md")
    if not network:
        return Check("feishu", PASS, "三项配置齐全；未联网测试", "加 --network 实测 tenant token")
    from .delivery.feishu import DeliveryError, tenant_token

    try:
        token = tenant_token(settings)
        return Check("feishu", PASS if token else FAIL, "tenant_access_token 获取成功" if token else "返回空 token")
    except DeliveryError as exc:
        return Check("feishu", FAIL, str(exc), "核对自建应用权限与 chat_id 是否属于同一租户")


def _check_webhook(settings: Settings) -> Check:
    if not settings.webhook_enabled:
        return Check("webhook", WARN, "未配置 Webhook（可选）", "需要时填写 WEBHOOK_URL")
    parsed = urlsplit(settings.webhook_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return Check("webhook", FAIL, "WEBHOOK_URL 不是 http(s) URL", "改成 https://... 或 http://...")
    return Check("webhook", PASS, f"已配置 {parsed.hostname}；发送时验证")


def _check_email(settings: Settings) -> Check:
    if not settings.email_enabled:
        return Check("email", WARN, "未配置邮件（可选）", "填写 SMTP_HOST / SMTP_TO / SMTP_FROM")
    return Check("email", PASS, f"已配置 {settings.smtp_host}:{settings.smtp_port}；发送时验证")


def _check_sources(settings: Settings, db: Database, network: bool) -> Check:
    rows = db.query("SELECT source_id, url FROM sources WHERE enabled=1 ORDER BY source_id LIMIT 3")
    if not rows:
        return Check("sources", WARN, "没有启用的信源", "运行 make seed，或在接入后启用信源")
    if not network:
        return Check("sources", PASS, f"{len(rows)} 个启用源；未联网测试", "加 --network 实测前 2 个源")
    ok: list[str] = []
    failed: list[str] = []
    for row in rows[:2]:
        try:
            if not is_allowed_url(row["url"], settings):
                failed.append(f"{row['source_id']} robots_disallow")
                continue
            result = safe_get(row["url"], settings=settings, max_bytes=256 * 1024)
            if result.status < 400:
                ok.append(row["source_id"])
            else:
                failed.append(f"{row['source_id']} HTTP {result.status}")
        except FetchError as exc:
            failed.append(f"{row['source_id']} {exc.code}")
    if ok and not failed:
        return Check("sources", PASS, f"可访问：{', '.join(ok)}")
    if ok:
        return Check("sources", WARN, f"可访问 {len(ok)} 个；失败：{', '.join(failed)}", "核对 URL、条款与 robots.txt")
    return Check("sources", FAIL, f"全部失败：{', '.join(failed)}", "用接入 Agent 重新探测或禁用失效源")


def run_doctor(settings: Settings, *, db: Database | None = None, network: bool = False) -> list[Check]:
    checks: list[Check] = []
    checks.append(
        Check("python", PASS if sys.version_info >= (3, 11) else FAIL, sys.version.split()[0], "需要 Python 3.11+")
    )

    try:
        settings.ensure_dirs()
        probe_file = settings.data_dir / ".doctor-write-test"
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink()
        checks.append(Check("directories", PASS, f"data={settings.data_dir} site={settings.site_dir}"))
    except OSError as exc:
        checks.append(Check("directories", FAIL, f"目录不可写：{exc}", "检查 DATA_DIR / SITE_DIR 权限"))

    database = db or Database(settings.db_url)
    try:
        meta = database.query_one("SELECT value_text FROM schema_meta WHERE key_name='schema_version'")
        counts = {}
        for table in ("signals", "sources", "channels", "channel_entries", "briefs"):
            row = database.query_one(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = int(row["n"]) if row else 0
        checks.append(
            Check(
                "database",
                PASS if meta else WARN,
                f"{database.backend} · schema {meta['value_text'] if meta else 'missing'} · "
                f"signals={counts['signals']} sources={counts['sources']} channels={counts['channels']}",
                "" if meta else "运行 make seed 初始化 schema 与示例数据",
            )
        )
        if counts["channels"] == 0:
            checks.append(Check("channels", WARN, "没有频道", "运行 make seed"))
        if counts["sources"] == 0:
            checks.append(Check("sources", WARN, "没有信源", "运行 make seed"))
    except Exception as exc:
        checks.append(
            Check("database", FAIL, f"无法连接数据库：{exc}", "检查 DB_URL；MySQL 需先建库，SQLite 目录需可写")
        )

    try:
        checks.append(_check_sources(settings, database, network))
    except Exception as exc:
        checks.append(Check("sources", WARN, f"无法检查信源：{exc}"))

    for name in ("sources.demo.json", "channels.demo.json", "taxonomy.demo.json", "region_aliases.json"):
        if not (ROOT / "seeds" / name).is_file():
            checks.append(Check("seeds", FAIL, f"缺少 seeds/{name}", "重新 clone 仓库或恢复 seeds/"))
            break
    else:
        checks.append(Check("seeds", PASS, "示例源 / 频道 / 词表齐全"))

    try:
        ZoneInfo(settings.tz)
        checks.append(Check("timezone", PASS, settings.tz))
    except Exception:
        checks.append(Check("timezone", FAIL, f"未知时区 {settings.tz}", "用 IANA 名称，如 Asia/Shanghai"))

    try:
        upcoming = next_run(settings.daily_cron, settings.tz)
        checks.append(Check("schedule", PASS, f"{settings.daily_cron} · 下次 {upcoming:%Y-%m-%d %H:%M %Z}"))
    except CronError as exc:
        checks.append(Check("schedule", FAIL, str(exc), "DAILY_CRON 用 5 段 cron，如 0 8 * * *"))

    busy = [port for port in (8000, 8080) if _port_in_use(port)]
    checks.append(
        Check(
            "ports",
            WARN if busy else PASS,
            f"占用：{busy}" if busy else "8000 / 8080 可用",
            "改 WEB_PORT / API_PORT，或先停止占用的服务" if busy else "",
        )
    )

    try:
        free_gb = shutil.disk_usage(settings.root).free / (1024**3)
        checks.append(Check("disk", PASS if free_gb > 1 else WARN, f"可用 {free_gb:.1f} GB"))
    except OSError as exc:
        checks.append(Check("disk", WARN, f"无法读取磁盘：{exc}"))

    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        checks.append(Check("memory", PASS, f"物理内存 {pages * page_size / (1024**3):.1f} GB"))
    except (ValueError, OSError, AttributeError):
        checks.append(Check("memory", PASS, "未检测（非 Unix）"))

    if settings.demo_mode:
        checks.append(
            Check("mode", WARN, "DEMO_MODE=1：合成数据，worker 默认不联网采集", "正式部署时设 DEMO_MODE=0")
        )
    else:
        checks.append(Check("mode", PASS, "DEMO_MODE=0"))

    checks.append(_check_llm(settings, network))
    checks.append(_check_feishu(settings, network))
    checks.append(_check_webhook(settings))
    checks.append(_check_email(settings))

    ssrf_ok = True
    for probe_url in ("http://127.0.0.1:8080/", "http://169.254.169.254/latest/meta-data/"):
        try:
            validate_url(probe_url, allowed_ports=(8080, 443))
            ssrf_ok = False
        except FetchError:
            pass
    checks.append(
        Check("ssrf", PASS if ssrf_ok else FAIL, "回环 / 云元数据地址均被拒绝" if ssrf_ok else "SSRF 防护自检失败", "不要部署")
    )
    return checks


def format_checks(checks: list[Check]) -> str:
    symbols = {PASS: "✓", WARN: "!", FAIL: "✗"}
    lines = []
    for check in checks:
        line = f"{symbols.get(check.status, '?')} {check.name:<12} {check.detail}"
        if check.fix and check.status != PASS:
            line += f"\n    ↳ {check.fix}"
        lines.append(line)
    failures = sum(1 for check in checks if check.status == FAIL)
    warnings = sum(1 for check in checks if check.status == WARN)
    lines.append("")
    lines.append(f"{len(checks)} 项检查 · {failures} 失败 · {warnings} 警告")
    return "\n".join(lines)
