"""The interface each operating system implements."""

from __future__ import annotations

import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Volume:
    """A mounted external drive."""

    path: Path
    label: str


class SchedulerError(RuntimeError):
    """Installing or removing the background schedule failed."""


class Platform(ABC):
    """OS-specific behaviour. Everything else in the package is OS-neutral."""

    name: str = "unknown"

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or Path.home()

    # -- standard folders -------------------------------------------------
    @abstractmethod
    def desktop_dir(self) -> Path: ...

    @abstractmethod
    def downloads_dir(self) -> Path: ...

    @abstractmethod
    def documents_dir(self) -> Path: ...

    @abstractmethod
    def media_dirs(self) -> list[Path]: ...

    # -- where the app keeps its own files --------------------------------
    @abstractmethod
    def config_dir(self) -> Path: ...

    @abstractmethod
    def data_dir(self) -> Path: ...

    @abstractmethod
    def log_dir(self) -> Path: ...

    # -- detection hooks ---------------------------------------------------
    def external_volumes(self, *, include_fixed_drives: bool = False) -> list[Volume]:
        return []

    def is_internet_download(self, path: Path) -> bool:
        """True if the OS marked this file as downloaded from the internet."""
        return False

    def is_cloud_placeholder(self, path: Path, st: os.stat_result) -> bool:
        """True for iCloud/OneDrive files whose data is not on this machine.

        Reading such a file would trigger a download, so they are skipped.
        """
        return False

    def protected_roots(self) -> list[Path]:
        """Folders the tool must never descend into."""
        return []

    # -- integration -------------------------------------------------------
    def notify(self, title: str, message: str) -> None:
        """Best-effort desktop notification. Must never raise."""
        return None

    def scheduled_command(self) -> list[str]:
        return [sys.executable, "-m", "review_sorter", "run", "--quiet"]

    def install_schedule(self, interval_minutes: int, command: list[str]) -> str:
        raise SchedulerError(f"Scheduling is not supported on {self.name}")

    def uninstall_schedule(self) -> str:
        raise SchedulerError(f"Scheduling is not supported on {self.name}")

    def schedule_installed(self) -> bool:
        return False
