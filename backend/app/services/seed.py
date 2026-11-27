"""Import compatibility shim.

Canonical seed module is :mod:`app.seed`; this allows both
``from app import seed`` and ``from app.services import seed``.
"""
from __future__ import annotations

from app.seed import *  # noqa: F403
from app.seed import 初始化库  # noqa: F401

__all__ = ["初始化库"]
