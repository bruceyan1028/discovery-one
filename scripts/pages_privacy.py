"""Project public delivery status and reject sensitive Pages files before upload."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ALLOWED = {".json", ".js", ".css", ".html", ".txt", ".woff", ".woff2", ".ttf",
           ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".avif", ".gif", ".mp3", ".m4a"}
PRIVATE = {"conversations", "app_secret", "smtp_password", "admin_token", "access_token",
           "api_key", "authorization", "private_ref", "client_secret", "refresh_token", "webhook"}
CHANNELS = {"feishu", "wecom", "dingtalk", "email", "webhook"}
CREDENTIAL = re.compile(r"(?i)\bBearer\s+[\w.=-]{24,}|(?:[?&](?:access_token|api_key|x-amz-signature)=|"
                        r"(?:open.feishu.cn/open-apis/bot/v2/hook/|qyapi.weixin.qq.com/cgi-bin/webhook/send\?key=))"
                        r"[^\s\x22]{8,}")
INTERNAL_ROUTE = re.compile(r"(?i)(?:[\"'`]\/api\/(?:account|auth|workbench|pipeline|source-assets)(?:[\"'`/?])|\bfetch\s*\(\s*[\"'`]\/api\/(?:account|auth|workbench|pipeline|source-assets))")


def public_delivery(data):
    if not isinstance(data, dict) or "delivery" not in data:
        return
    rows = data["delivery"]["channels"]
    data["delivery"] = {"channels": [
        {"id": row["id"], "enabled": row.get("enabled") is True}
        for row in rows if row["id"] in CHANNELS
    ]}


def check(value):
    if isinstance(value, list):
        for item in value:
            check(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key.casefold() in PRIVATE and item:
                raise ValueError("private field in public export")
            check(item)
    elif isinstance(value, str) and CREDENTIAL.search(value):
        raise ValueError("credential in public export")


def protect(root: Path):
    if not (root / "index.html").is_file():
        raise ValueError("missing Pages entry point")
    for p in root.rglob("*"):
        if p.is_symlink() or p.name.startswith(".") and p.name != ".nojekyll":
            raise ValueError("hidden file or link in public export")
        if p.is_dir() or p.name == ".nojekyll" and not p.stat().st_size:
            continue
        if p.suffix.lower() not in ALLOWED or p.name.lower() in {
            "conversations.json", "model.json", "dependencies.json", "credentials.json", "secrets.json",
        }:
            raise ValueError("unexpected file in public export")
        if p.suffix.lower() == ".json":
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and "delivery" in obj:
                public_delivery(obj)
                p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            check(obj)
        elif p.suffix.lower() in {".js", ".html", ".txt", ".css", ".svg"}:
            text = p.read_text(encoding="utf-8")
            if CREDENTIAL.search(text) or INTERNAL_ROUTE.search(text):
                raise ValueError("credential in public asset")


if __name__ == "__main__":
    protect(Path(sys.argv[1]))
