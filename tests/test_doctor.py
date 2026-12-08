from __future__ import annotations

from app.doctor import PASS, run_doctor


def test_doctor_offline_checks(tmp_path, settings, db):
    settings.ensure_dirs()
    checks = run_doctor(settings, db=db, network=False)
    names = {check.name for check in checks}
    assert {"python", "database", "directories", "timezone", "schedule", "ssrf"} <= names
    ssrf = next(check for check in checks if check.name == "ssrf")
    assert ssrf.status == PASS
    assert all(check.status in {"pass", "warn", "fail"} for check in checks)
