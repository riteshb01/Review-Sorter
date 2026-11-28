"""Logging: a rotating log file always, console output based on verbosity."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "review_sorter"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure_logging(log_dir: Path | None, verbosity: int = 0) -> logging.Logger:
    """verbosity: -1 quiet, 0 warnings, 1 info, 2+ debug."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.propagate = False

    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_dir / "review-sorter.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
            )
            file_handler.setLevel(logging.DEBUG if verbosity >= 2 else logging.INFO)
            file_handler.setFormatter(logging.Formatter(_FORMAT))
            logger.addHandler(file_handler)
        except OSError:
            pass  # logging must never stop the tool from working

    # pythonw (used by the Windows scheduled task) has no stderr.
    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        level = {-1: logging.ERROR, 0: logging.WARNING, 1: logging.INFO}.get(
            verbosity, logging.DEBUG
        )
        console.setLevel(level)
        console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        logger.addHandler(console)

    return logger
