"""Command-line entry point for Discovery One."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import __version__
from .brief import build_brief, build_daily
from .channels import recompute_channels
from .config import get_settings
from .db import init_database
from .doctor import format_checks, run_doctor
from .onboarding import probe as probe_url
from .onboarding import run_trial, save_candidate
from .pipeline.collect import collect_all
from .pipeline.seed import seed_channels, seed_demo, seed_sources
from .pipeline.tagging import analyze_pending


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _db(args: argparse.Namespace):
    settings = get_settings()
    return init_database(settings), settings


def cmd_seed(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    if args.no_signals:
        result: dict[str, Any] = {
            "sources": seed_sources(db, force=args.refresh, path=settings.sources_file),
            "channels": seed_channels(db, path=settings.channels_file),
        }
    else:
        result = seed_demo(db, settings, refresh_signals=args.refresh, force_sources=args.refresh)
    if args.refresh:
        result["channels"] = recompute_channels(db)["memberships"]
    _print(result)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    result: dict[str, Any] = {}
    result["seed"] = seed_demo(db, settings, refresh_signals=True, force_sources=True)
    result["analyze"] = analyze_pending(db, settings)
    result["channels"] = recompute_channels(db)
    result["brief"] = build_daily(db, settings)
    _print(result)
    print("启动 API：make api", file=sys.stderr)
    return 0


def cmd_papers(args: argparse.Namespace) -> int:
    from .papers import qualify

    db, settings = _db(args)
    _print(qualify(db, settings, days=args.days, use_openalex=args.openalex))
    return 0


def cmd_relevance(args: argparse.Namespace) -> int:
    from .relevance import recompute

    db, settings = _db(args)
    _print(recompute(db, settings, days=args.days, use_llm=not args.no_llm))
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    result: dict[str, Any] = collect_all(
        db, settings, source_ids=args.source or None, force=args.force
    )
    if args.uda_xhs:
        from .pipeline.uda_xhs import ingest_uda_xhs

        result["uda_xhs"] = ingest_uda_xhs(db, settings)
    _print(result)
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(analyze_pending(db, settings, limit=args.limit, force=args.force))
    return 0


def cmd_mirror(args: argparse.Namespace) -> int:
    from .pipeline.mirror import mirror_prod_signals

    db, settings = _db(args)
    _print(mirror_prod_signals(db, settings))
    return 0


def cmd_channels(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(recompute_channels(db))
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(build_brief(db, settings, kind=args.kind, day=args.day, per_channel=args.per_channel))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from .worker import run_pipeline

    db, settings = _db(args)
    _print(
        run_pipeline(
            db,
            settings,
            collect_network=args.collect,
            refresh_demo=args.refresh_demo,
            weekly=args.weekly,
        )
    )
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .snapshot import write_snapshot

    db, settings = _db(args)
    _print(write_snapshot(db, settings, days=args.days))
    return 0


def cmd_board(args: argparse.Namespace) -> int:
    from .databoard import refresh_into

    _, settings = _db(args)
    _print(refresh_into(settings))
    return 0


def cmd_serve_api(args: argparse.Namespace) -> int:
    from .api import run_api

    run_api(args.host, args.port, worker=args.worker)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import run_stdio

    run_stdio()
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    settings = get_settings()
    db = None
    try:
        db = init_database(settings)
    except Exception:
        db = None
    checks = run_doctor(settings, db=db, network=args.network)
    if args.json:
        _print([check.to_dict() for check in checks])
    else:
        print(format_checks(checks))
    return 1 if any(check.status == "fail" for check in checks) else 0


def cmd_feishu(args: argparse.Namespace) -> int:
    from .delivery.feishu import DeliveryError, send_daily

    db, settings = _db(args)
    try:
        result = send_daily(db, settings, dry_run=args.dry_run)
    except DeliveryError as exc:
        print(f"飞书发送失败：{exc}", file=sys.stderr)
        return 2
    _print(result)
    return 0


def _cmd_sources_platform(db, args) -> int:
    """List every source in its platform group, or pin/release one source's group."""
    from . import subscriptions
    from .query import list_sources
    from .snapshot import CATS, _platform

    if args.set or args.clear:
        failed = 0
        for pair in args.set:
            sid, _, cat = pair.partition("=")
            try:
                result = subscriptions.set_platform(db, sid.strip(), cat.strip() or None)
            except subscriptions.SubscriptionError as exc:
                print(f"失败：{exc}", file=sys.stderr)
                failed = 1
                continue
            print(f"{result['source_id']}: {result['platform'] or '自动'}（生效 {result['effective']}）")
        for sid in args.clear:
            try:
                result = subscriptions.set_platform(db, sid.strip(), None)
            except subscriptions.SubscriptionError as exc:
                print(f"失败：{exc}", file=sys.stderr)
                failed = 1
                continue
            print(f"{result['source_id']}: 已清除覆盖（生效 {result['effective']}）")
        return failed

    grouped: dict[str, list[dict]] = {}
    for source in list_sources(db):
        grouped.setdefault(_platform(source), []).append(source)
    for cat, label in CATS:
        items = grouped.get(cat, [])
        print(f"\n== {cat} · {label}（{len(items)}）")
        for source in items:
            override = str((source.get("config") or {}).get("platform") or "").strip()
            mark = "set " if override else "auto"
            print(f"  [{mark}] {source['source_id']:<32} {source['type']:<12} {source['url'][:64]}")
    pinned = sum(
        1
        for group in grouped.values()
        for source in group
        if str((source.get("config") or {}).get("platform") or "").strip()
    )
    print(f"\n共 {sum(len(v) for v in grouped.values())} 个源，其中 {pinned} 个手动指定，其余自动推断。")
    print("用法：sources platform --set arxiv-cs-ai=paper  |  sources platform --clear arxiv-cs-ai")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    from .sources_admin import SourceAdminError, apply_sources, health_report, import_opml, load_rows

    db, _settings = _db(args)
    try:
        if args.sources_command == "platform":
            return _cmd_sources_platform(db, args)
        if args.sources_command == "apply":
            rows = load_rows(args.path)
            result = apply_sources(
                db,
                rows,
                dry_run=args.dry_run,
                prune=args.prune,
                keep_enabled=args.keep_enabled,
            )
            _print(result)
            return 0
        if args.sources_command == "opml":
            _print(import_opml(args.path, args.out))
            return 0
        if args.sources_command == "health":
            _print(health_report(db, fail_only=args.fail_only))
            return 0
    except SourceAdminError as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 2
    return 2


def cmd_deliver(args: argparse.Namespace) -> int:
    from .delivery.digest import build_digest
    from .delivery.email import send_digest as send_email_digest
    from .delivery.errors import DeliveryError
    from .delivery.feishu import send_daily
    from .delivery.webhook import send_digest as send_webhook_digest

    db, settings = _db(args)
    configured = []
    if settings.feishu_enabled:
        configured.append("feishu")
    if settings.webhook_enabled:
        configured.append("webhook")
    if settings.email_enabled:
        configured.append("email")
    channels = args.channel or configured
    if not channels:
        print("没有已配置的推送渠道；设置 FEISHU_* / WEBHOOK_URL / SMTP_* 后重试。", file=sys.stderr)
        return 2
    digest = None
    if any(channel != "feishu" for channel in channels):
        digest = build_digest(db, settings)
    result: dict[str, Any] = {}
    failed = False
    for channel in channels:
        try:
            if channel == "feishu":
                result["feishu"] = send_daily(db, settings, dry_run=args.dry_run)
            elif channel == "webhook":
                result["webhook"] = send_webhook_digest(settings, digest or build_digest(db, settings), dry_run=args.dry_run)
            elif channel == "email":
                result["email"] = send_email_digest(settings, digest or build_digest(db, settings), dry_run=args.dry_run)
            else:
                result[channel] = {"ok": False, "error": "unknown channel"}
                failed = True
        except DeliveryError as exc:
            result[channel] = {"ok": False, "error": str(exc)}
            failed = True
    _print(result)
    return 1 if failed else 0


def cmd_onboard(args: argparse.Namespace) -> int:
    from .fetch import FetchError
    from .onboarding import OnboardingError, ProbeError

    db, settings = _db(args)
    try:
        result = probe_url(args.url, settings)
    except (ProbeError, FetchError) as exc:
        print(f"探测失败：{getattr(exc, 'code', 'error')}: {exc}", file=sys.stderr)
        return 2
    _print(result)
    candidates = result.get("candidates") or []
    try:
        if args.trial is not None:
            if args.trial >= len(candidates):
                print(f"候选序号越界：0..{len(candidates) - 1}", file=sys.stderr)
                return 2
            _print(run_trial(candidates[args.trial], settings, limit=args.limit))
        if args.save is not None:
            if args.save >= len(candidates):
                print(f"候选序号越界：0..{len(candidates) - 1}", file=sys.stderr)
                return 2
            _print(
                save_candidate(
                    db,
                    candidates[args.save],
                    settings,
                    name=args.name,
                    tier=args.tier,
                    confirm_license=args.confirm_license,
                    enabled=args.enable,
                )
            )
    except OnboardingError as exc:
        print(f"失败：{exc.code}: {exc}", file=sys.stderr)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="discovery-one", description="Self-hostable AI industry intelligence site")
    parser.add_argument("--version", action="version", version=f"discovery-one {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed", help="load demo sources, channels and synthetic signals")
    seed.add_argument("--refresh", action="store_true", help="re-date demo signals and recompute channels")
    seed.add_argument("--no-signals", action="store_true", help="load sources and channels only; skip synthetic demo signals")
    seed.set_defaults(func=cmd_seed)

    demo = sub.add_parser("demo", help="seed + analyze + channels + brief (offline)")
    demo.set_defaults(func=cmd_demo)

    collect = sub.add_parser("collect", help="fetch enabled sources (network)")
    collect.add_argument("--source", action="append", help="only these source ids (repeatable)")
    collect.add_argument("--force", action="store_true", help="ignore per-source cadence")
    collect.add_argument(
        "--uda-xhs", action="store_true", help="also consume pending UDA 小红书 batches"
    )
    collect.set_defaults(func=cmd_collect)

    papers = sub.add_parser("papers", help="qualify arXiv papers (venue + citations + lexicon)")
    papers_sub = papers.add_subparsers(dest="papers_command", required=True)
    papers_qualify = papers_sub.add_parser("qualify", help="score papers and write their relevance")
    papers_qualify.add_argument("--days", type=int, default=30, help="window in days (default 30)")
    papers_qualify.add_argument("--openalex", action="store_true", help="also look up citations/venue (slow, historical papers)")
    papers_qualify.set_defaults(func=cmd_papers)

    relevance = sub.add_parser("relevance", help="recompute AI relevance (lexicon + LLM gate)")
    relevance.add_argument("--no-llm", action="store_true", help="lexicon only, skip the model check")
    relevance.add_argument("--days", type=int, default=30, help="window in days (default 30)")
    relevance.set_defaults(func=cmd_relevance)

    analyze = sub.add_parser("analyze", help="tag unanalysed signals")
    analyze.add_argument("--force", action="store_true", help="re-analyse all signals")
    analyze.add_argument("--limit", type=int, default=2000)
    analyze.set_defaults(func=cmd_analyze)

    mirror = sub.add_parser("mirror", help="copy recent production-schema signals into this database")
    mirror.set_defaults(func=cmd_mirror)

    channels = sub.add_parser("channels", help="recompute channel membership")
    channels.set_defaults(func=cmd_channels)

    brief = sub.add_parser("brief", help="build a daily or weekly brief")
    brief.add_argument("--kind", choices=["daily", "weekly"], default="daily")
    brief.add_argument("--day", help="YYYY-MM-DD (daily) or the label day (weekly)")
    brief.add_argument("--per-channel", type=int, default=8)
    brief.set_defaults(func=cmd_brief)

    run = sub.add_parser("run", help="run the whole pipeline once")
    run.add_argument("--collect", dest="collect", action="store_true", default=None, help="force network collection")
    run.add_argument("--no-collect", dest="collect", action="store_false")
    run.add_argument("--refresh-demo", action="store_true")
    run.add_argument("--weekly", action="store_true", default=None)
    run.set_defaults(func=cmd_run)

    export = sub.add_parser("export", help="write the workbench snapshot (site/data/discovery-one.json)")
    export.add_argument("--days", type=int, default=30, help="window in days (default 30)")
    export.set_defaults(func=cmd_export)

    board = sub.add_parser("board", help="refresh the industry data board (benchmarks, trends, funding, quotes)")
    board.add_argument("--output", help="write only this file instead of the standard targets")
    board.set_defaults(func=cmd_board)

    api = sub.add_parser("serve-api", help="serve REST API + /mcp")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8080)
    api.add_argument(
        "--worker",
        action="store_true",
        help="also run the daily pipeline in this process (or set WORKER_IN_PROCESS=1)",
    )
    api.set_defaults(func=cmd_serve_api)

    mcp = sub.add_parser("mcp", help="run the MCP server on stdio")
    mcp.set_defaults(func=cmd_mcp)

    doctor = sub.add_parser("doctor", help="environment self-check")
    doctor.add_argument("--network", action="store_true", help="also test model endpoint and Feishu token")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    feishu = sub.add_parser("feishu", help="send the daily card to a Feishu group")
    feishu.add_argument("--dry-run", action="store_true", help="print the card JSON without sending")
    feishu.set_defaults(func=cmd_feishu)

    sources = sub.add_parser("sources", help="apply source seeds, import OPML, or inspect source health")
    sources_sub = sources.add_subparsers(dest="sources_command", required=True)
    sources_apply = sources_sub.add_parser("apply", help="apply a browser-workbench seed file")
    sources_apply.add_argument("path", help="JSON seed file (array or {sources: [...]})")
    sources_apply.add_argument("--dry-run", action="store_true", help="only print the plan")
    sources_apply.add_argument("--prune", action="store_true", help="disable sources missing from the file instead of deleting them")
    sources_apply.add_argument("--keep-enabled", action="store_true", help="do not change enabled state of existing sources")
    sources_apply.set_defaults(func=cmd_sources)
    sources_opml = sources_sub.add_parser("opml", help="convert an OPML subscription list into a seed file")
    sources_opml.add_argument("path", help="OPML file")
    sources_opml.add_argument("--out", default="sources.opml.json", help="output seed path")
    sources_opml.set_defaults(func=cmd_sources)
    sources_health = sources_sub.add_parser("health", help="source-level collection health")
    sources_health.add_argument("--fail-only", action="store_true", help="only show sources with non-ok status")
    sources_health.set_defaults(func=cmd_sources)
    sources_platform = sources_sub.add_parser(
        "platform", help="list sources by platform group, or pin/release a source's group"
    )
    sources_platform.add_argument("--list", action="store_true", help="print every source grouped by platform (default)")
    sources_platform.add_argument(
        "--set", action="append", default=[], metavar="ID=PLATFORM", help="pin a source's group; repeatable"
    )
    sources_platform.add_argument(
        "--clear", action="append", default=[], metavar="ID", help="drop the pin, back to the automatic guess"
    )
    sources_platform.set_defaults(func=cmd_sources)

    deliver = sub.add_parser("deliver", help="send the daily digest to webhook / email / Feishu")
    deliver.add_argument("--channel", action="append", choices=["feishu", "webhook", "email"], help="repeatable; default is every configured channel")
    deliver.add_argument("--dry-run", action="store_true", help="print payload without sending")
    deliver.set_defaults(func=cmd_deliver)

    onboard = sub.add_parser("onboard", help="probe a URL for supported source structures")
    onboard.add_argument("url")
    onboard.add_argument("--trial", type=int, metavar="N", help="trial candidate N")
    onboard.add_argument("--save", type=int, metavar="N", help="save candidate N as a disabled source")
    onboard.add_argument("--name", help="source display name")
    onboard.add_argument("--tier", default="community")
    onboard.add_argument("--enable", action="store_true", help="enable the saved source immediately")
    onboard.add_argument("--confirm-license", action="store_true", help="confirm you checked the source's terms")
    onboard.add_argument("--limit", type=int, default=5)
    onboard.add_argument("--json", action="store_true", help="print JSON output (the default)")
    onboard.set_defaults(func=cmd_onboard)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
