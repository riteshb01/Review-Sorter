"""Plain data types passed between the scanner, engine and CLI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Category(str, Enum):
    """Top-level folders inside Review."""

    INTERNET_DOWNLOADS = "Internet Downloads"
    DOCUMENTS = "Documents"
    EXTERNAL = "External Drives"


class Action(str, Enum):
    MOVE = "move"
    COPY = "copy"


@dataclass(frozen=True)
class Source:
    """A folder tree to scan."""

    path: Path
    category: Category
    external: bool = False
    label: str | None = None
    # Treat oversized top-level folders (e.g. an unzipped archive) as one item.
    collect_top_level_dirs: bool = False


@dataclass(frozen=True)
class Candidate:
    """A file or folder that exceeds the size limit."""

    path: Path
    size: int
    source: Source
    is_dir: bool = False
    internet_origin: bool = False

    @property
    def review_subdir(self) -> Path:
        """Where inside the Review folder this item belongs."""
        if self.source.category is Category.EXTERNAL:
            return Path(Category.EXTERNAL.value) / _safe_label(self.source.label)
        if self.source.category is Category.INTERNET_DOWNLOADS or self.internet_origin:
            return Path(Category.INTERNET_DOWNLOADS.value)
        return Path(Category.DOCUMENTS.value)


def _safe_label(label: str | None) -> str:
    text = (label or "").strip() or "Drive"
    for bad in '<>:"/\\|?*':
        text = text.replace(bad, "_")
    return text
