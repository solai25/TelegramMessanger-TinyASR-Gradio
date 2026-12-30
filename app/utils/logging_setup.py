"""Logging: rotating file in logs/ + console. Keep log messages ASCII-only."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from app import config

_CONFIGURED = False


def setup_logging(level: int = logging.INFO) -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(config.LOGS / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)
    # Keep noisy third-party loggers under control.
    for noisy in ("httpx", "httpcore", "urllib3", "gradio", "uvicorn.access", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _CONFIGURED = True
