"""Small helpers shared across modules."""

from __future__ import annotations

import os
import sys
from pathlib import Path

MB = 1024 * 1024

_UNITS = ("B", "KB", "MB", "GB", "TB")

# macOS (APFS default) and Windows (NTFS) are case-insensitive.
_CASE_INSENSITIVE = sys.platform in ("darwin", "win32")


def human_size(num_bytes: float) -> str:
    """Format a byte count as a short human-readable string."""
    size = float(num_bytes)
    for unit in _UNITS:
        if abs(size) < 1024 or unit == _UNITS[-1]:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"  # pragma: no cover


def path_key(path: Path | str) -> str:
    """Normalised string used to compare paths on this OS."""
    key = os.path.normcase(os.path.abspath(str(path)))
    return key.casefold() if _CASE_INSENSITIVE else key


def is_within(path: Path | str, parent: Path | str) -> bool:
    """True if ``path`` equals ``parent`` or lives somewhere beneath it."""
    child, root = path_key(path), path_key(parent)
    if child == root:
        return True
    root = root.rstrip(os.sep) + os.sep
    return child.startswith(root)


def shorten_home(path: Path | str) -> str:
    """Display a path with the home directory collapsed to ``~``."""
    text = str(path)
    home = str(Path.home())
    if is_within(text, home):
        return "~" + text[len(home) :]
    return text
