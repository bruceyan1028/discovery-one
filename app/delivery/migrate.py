"""Offline migration. Default is an inventory without secret values."""
import argparse
import json

from ..config import get_settings
from ..db import Database
from . import storage
from .errors import DeliveryError


def migrate(db, apply=False):
    pending = []
    for row in db.query("SELECT channel, config FROM delivery_config"):
        channel, raw = row["channel"], row["config"]
        cfg = storage.load(channel, raw)
        if cfg and "private_ref" not in json.loads(raw):
            pending.append((channel, raw, cfg))
    details = db.query_one("SELECT COUNT(*) AS n FROM delivery_logs WHERE detail <> ''")["n"]
    if apply:
        for channel, raw, cfg in pending:
            ref = storage.store(channel, cfg)
            if db.execute("UPDATE delivery_config SET config=? WHERE channel=? AND config=?", (ref, channel, raw)) != 1:
                raise DeliveryError("Concurrent update. Stop writers and retry.")
        db.execute("UPDATE delivery_logs SET detail='' WHERE detail <> ''")
        if db.backend == "sqlite" and (pending or details):
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return migrate(db)
    return {"legacy_channels": len(pending), "log_details": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(migrate(Database(get_settings().db_url), args.apply))
