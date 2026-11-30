"""Backwards-compatible import path; the parser lives in app.robots."""

from ..robots import first_disallowed_path, is_allowed

__all__ = ["first_disallowed_path", "is_allowed"]
