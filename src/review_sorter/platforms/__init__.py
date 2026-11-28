"""Pick the right Platform implementation for the running OS."""

from __future__ import annotations

import sys
from functools import lru_cache

from review_sorter.platforms.base import Platform, SchedulerError, Volume

__all__ = ["Platform", "SchedulerError", "Volume", "get_platform", "is_supported"]


def is_supported() -> bool:
    return sys.platform in ("darwin", "win32")


@lru_cache(maxsize=1)
def get_platform() -> Platform:
    if sys.platform == "darwin":
        from review_sorter.platforms.macos import MacOSPlatform

        return MacOSPlatform()
   
    if sys.platform == "win32":
        from review_sorter.platforms.windows import WindowsPlatform

        return WindowsPlatform()
    from review_sorter.platforms.generic import GenericPlatform

    return GenericPlatform()
