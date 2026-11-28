"""Fallback for other POSIX systems (Linux). Used for development and CI.

macOS and Windows are the supported targets; this keeps the tool usable
elsewhere without scheduling or OS-specific detection.
"""

from __future__ import annotations

import os
from pathlib import Path

from review_sorter.platforms.base import Platform, Volume


class GenericPlatform(Platform):
    name = "Generic POSIX"

    def _xdg(self, key: str, default: str) -> Path:
        config = self.home / ".config" / "user-dirs.dirs"
        if config.is_file():
            for line in config.read_text(errors="ignore").splitlines():
                if line.startswith(f"XDG_{key}_DIR="):
                    value = line.split("=", 1)[1].strip().strip('"')
                    return Path(value.replace("$HOME", str(self.home)))
        return self.home / default

    def desktop_dir(self) -> Path:
        return self._xdg("DESKTOP", "Desktop")

    def downloads_dir(self) -> Path:
        return self._xdg("DOWNLOAD", "Downloads")

    def documents_dir(self) -> Path:
        return self._xdg("DOCUMENTS", "Documents")

    def media_dirs(self) -> list[Path]:
        return [
            self._xdg("VIDEOS", "Videos"),
            self._xdg("MUSIC", "Music"),
            self._xdg("PICTURES", "Pictures"),
        ]

    def config_dir(self) -> Path:
        base = os.environ.get("XDG_CONFIG_HOME")
        return (Path(base) if base else self.home / ".config") / "review-sorter"

    def data_dir(self) -> Path:
        base = os.environ.get("XDG_DATA_HOME")
        return (Path(base) if base else self.home / ".local" / "share") / "review-sorter"

    def log_dir(self) -> Path:
        return self.data_dir() / "logs"

    def external_volumes(self, *, include_fixed_drives: bool = False) -> list[Volume]:
        user = os.environ.get("USER", "")
        found: list[Volume] = []
        for base in (Path("/media") / user, Path("/run/media") / user):
            if base.is_dir():
                for entry in sorted(base.iterdir()):
                    if entry.is_dir() and os.path.ismount(entry):
                        found.append(Volume(entry, entry.name))
        return found
