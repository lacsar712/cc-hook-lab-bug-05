"""启用灯读写分裂读轨审计。"""
from __future__ import annotations

from app.services import lamp as core
from app.services import lamp_cutover as cutover
from app.services import lamp_dualwrite as dual


def audit_summary() -> dict:
    return {
        "title": "启用灯读写分裂审计",
        "core": core.dashboard(),
        "cutover": cutover.board(),
        "dualwrite": dual.dual_board(),
        "half": core.half_fix_display(),
    }
