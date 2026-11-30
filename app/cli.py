"""Command-line entry point for Discovery Lite."""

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
from .pipeline.seed import seed_demo
from .pipeline.tagging import analyze_pending
from .site import build_site


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _db(args: argparse.Namespace):
    settings = get_settings()
    return init_database(settings), settings


def cmd_seed(args: argparse.Namespace) -> int:
    db, settings = _db(args)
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
    result["site"] = build_site(db, settings)
    _print(result)
    print(f"\n站点已生成：{settings.site_dir}/index.html", file=sys.stderr)
    print("启动站点：make web    启动 API：make api", file=sys.stderr)
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(collect_all(db, settings, source_ids=args.source or None))
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(analyze_pending(db, settings, limit=args.limit, force=args.force))
    return 0


def cmd_channels(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(recompute_channels(db))
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(build_brief(db, settings, kind=args.kind, day=args.day, per_channel=args.per_channel))
    return 0


def cmd_site(args: argparse.Namespace) -> int:
    db, settings = _db(args)
    _print(build_site(db, settings))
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


def cmd_serve_api(args: argparse.Namespace) -> int:
    from .api import run_api

    run_api(args.host, args.port)
    return 0


def cmd_serve_web(args: argparse.Namespace) -> int:
    from .web import run_web

    run_web(args.host, args.port)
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
    parser = argparse.ArgumentParser(prog="discovery-lite", description="Self-hostable AI industry intelligence site")
    parser.add_argument("--version", action="version", version=f"discovery-lite {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed", help="load demo sources, channels and synthetic signals")
    seed.add_argument("--refresh", action="store_true", help="re-date demo signals and recompute channels")
    seed.set_defaults(func=cmd_seed)

    demo = sub.add_parser("demo", help="seed + analyze + channels + brief + site (offline)")
    demo.set_defaults(func=cmd_demo)

    collect = sub.add_parser("collect", help="fetch enabled sources (network)")
    collect.add_argument("--source", action="append", help="only these source ids (repeatable)")
    collect.set_defaults(func=cmd_collect)

    analyze = sub.add_parser("analyze", help="tag unanalysed signals")
    analyze.add_argument("--force", action="store_true", help="re-analyse all signals")
    analyze.add_argument("--limit", type=int, default=2000)
    analyze.set_defaults(func=cmd_analyze)

    channels = sub.add_parser("channels", help="recompute channel membership")
    channels.set_defaults(func=cmd_channels)

    brief = sub.add_parser("brief", help="build a daily or weekly brief")
    brief.add_argument("--kind", choices=["daily", "weekly"], default="daily")
    brief.add_argument("--day", help="YYYY-MM-DD (daily) or the label day (weekly)")
    brief.add_argument("--per-channel", type=int, default=8)
    brief.set_defaults(func=cmd_brief)

    site = sub.add_parser("site", help="regenerate the static site")
    site.set_defaults(func=cmd_site)

    run = sub.add_parser("run", help="run the whole pipeline once")
    run.add_argument("--collect", dest="collect", action="store_true", default=None, help="force network collection")
    run.add_argument("--no-collect", dest="collect", action="store_false")
    run.add_argument("--refresh-demo", action="store_true")
    run.add_argument("--weekly", action="store_true", default=None)
    run.set_defaults(func=cmd_run)

    api = sub.add_parser("serve-api", help="serve REST API + /mcp")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8080)
    api.set_defaults(func=cmd_serve_api)

    web = sub.add_parser("serve-web", help="serve the generated static site")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.set_defaults(func=cmd_serve_web)

    mcp = sub.add_parser("mcp", help="run the MCP server on stdio")
    mcp.set_defaults(func=cmd_mcp)

    doctor = sub.add_parser("doctor", help="environment self-check")
    doctor.add_argument("--network", action="store_true", help="also test model endpoint and Feishu token")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    feishu = sub.add_parser("feishu", help="send the daily card to a Feishu group")
    feishu.add_argument("--dry-run", action="store_true", help="print the card JSON without sending")
    feishu.set_defaults(func=cmd_feishu)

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
