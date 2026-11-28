"""Decides what the scanner may touch.

The guiding principle is to be conservative: anything that belongs to the OS,
an application, a code project or a sync engine is left alone.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from review_sorter.platforms.base import Platform
from review_sorter.utils import is_within, path_key

# In-progress downloads from Chrome, Edge, Firefox, Safari, Opera, uTorrent.
PARTIAL_DOWNLOAD_SUFFIXES = frozenset(
    {".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp", ".!ut", ".!qb"}
)

# Folder names owned by the OS, apps, or developer tooling (compared case-insensitively).
SKIP_DIR_NAMES = frozenset(
    name.casefold()
    for name in (
        # Windows
        "System Volume Information",
        "$RECYCLE.BIN",
        "$Recycle.Bin",
        "RECYCLER",
        "Windows",
        "Program Files",
        "Program Files (x86)",
        "ProgramData",
        "AppData",
        "WindowsApps",
        "My Games",
        # macOS
        "Library",
        "System",
        "Applications",
        "Photos Library.photoslibrary",
        # sync / VM / containers
        "OneDrive - Personal",
        "VirtualBox VMs",
        "Parallels",
        "Virtual Machines.localized",
        "Docker",
        "UTM",
        # developer tooling
        "node_modules",
        "venv",
        "site-packages",
        "__pycache__",
        "Pods",
        "DerivedData",
    )
)

# Things that look like folders but are really apps, libraries or packages.
BUNDLE_SUFFIXES = frozenset(
    {
        ".app",
        ".framework",
        ".bundle",
        ".plugin",
        ".kext",
        ".photoslibrary",
        ".musiclibrary",
        ".tvlibrary",
        ".imovielibrary",
        ".fcpbundle",
        ".logicx",
        ".pvm",
        ".vmwarevm",
        ".utm",
        ".xcodeproj",
        ".xcworkspace",
        ".download",
        ".sparsebundle",
        ".backupbundle",
    }
)

# A folder containing any of these is a project; its files are left in place.
PROJECT_MARKERS = (
    ".git",
    ".hg",
    ".svn",
    "package.json",
    "pyproject.toml",
    "setup.py",
    "requirements.txt",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "Gemfile",
    "composer.json",
    "CMakeLists.txt",
    "Makefile",
)


class Rules:
    def __init__(
        self,
        *,
        platform: Platform,
        review_dir: Path,
        exclude: Iterable[Path] = (),
        ignored: Iterable[Path] = (),
        settle_seconds: int = 60,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._platform = platform
        self._review_dir = review_dir
        self._blocked_roots = [review_dir, *exclude, *platform.protected_roots()]
        self._ignored = {path_key(p) for p in ignored}
        self._settle = settle_seconds
        self._clock = clock

    def is_blocked(self, path: Path) -> bool:
        """Inside the Review folder, a user exclusion, or an OS-protected location."""
        return any(is_within(path, root) for root in self._blocked_roots)

    def is_ignored(self, path: Path) -> bool:
        """Items the user previously restored; they chose to keep them."""
        return path_key(path) in self._ignored

    def recently_modified(self, mtime: float) -> bool:
        return self._clock() - mtime < self._settle

    def skip_dir(self, path: Path) -> bool:
        name = path.name
        if name.startswith(".") or name.startswith("~$"):
            return True
        if name.casefold() in SKIP_DIR_NAMES:
            return True
        if path.suffix.casefold() in BUNDLE_SUFFIXES:
            return True
        return self.is_blocked(path) or self.is_ignored(path)

    def skip_file(self, path: Path, st: os.stat_result) -> str | None:
        """Return a short reason to skip this file, or None to allow it."""
        name = path.name
        if name.startswith(".") or name.startswith("~$"):
            return "hidden"
        if path.suffix.casefold() in PARTIAL_DOWNLOAD_SUFFIXES:
            return "download in progress"
        if self.recently_modified(st.st_mtime):
            return "recently modified"
        if self._platform.is_cloud_placeholder(path, st):
            return "cloud-only file"
        if self.is_ignored(path):
            return "previously restored"
        if self.is_blocked(path):
            return "excluded"
        return None

    @staticmethod
    def is_project(path: Path) -> bool:
        try:
            return any((path / marker).exists() for marker in PROJECT_MARKERS)
        except OSError:
            return True  # unreadable: leave it alone
