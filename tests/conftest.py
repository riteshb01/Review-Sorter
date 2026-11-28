from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from review_sorter.config import Config
from review_sorter.ledger import Ledger
from review_sorter.platforms.base import Platform, Volume

OLD = time.time() - 3600  # an hour ago: past the settle window


class FakePlatform(Platform):
    """A platform rooted in a temp directory, with controllable OS hooks."""

    name = "Fake"

    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.volumes: list[Volume] = []
        self.internet: set[Path] = set()
        self.placeholders: set[Path] = set()
        self.notifications: list[tuple[str, str]] = []
        for d in (
            self.desktop_dir(),
            self.downloads_dir(),
            self.documents_dir(),
            *self.media_dirs(),
        ):
            d.mkdir(parents=True, exist_ok=True)

    def desktop_dir(self) -> Path:
        return self.home / "Desktop"

    def downloads_dir(self) -> Path:
        return self.home / "Downloads"

    def documents_dir(self) -> Path:
        return self.home / "Documents"

    def media_dirs(self) -> list[Path]:
        return [self.home / "Movies"]

    def config_dir(self) -> Path:
        return self.home / ".config" / "rs"

    def data_dir(self) -> Path:
        return self.home / ".data" / "rs"

    def log_dir(self) -> Path:
        return self.home / ".data" / "rs" / "logs"

    def protected_roots(self) -> list[Path]:
        return [self.home / "Library"]

    def external_volumes(self, *, include_fixed_drives: bool = False) -> list[Volume]:
        return self.volumes

    def is_internet_download(self, path: Path) -> bool:
        return path in self.internet

    def is_cloud_placeholder(self, path: Path, st: os.stat_result) -> bool:
        return path in self.placeholders

    def notify(self, title: str, message: str) -> None:
        self.notifications.append((title, message))


def make_file(path: Path, size: int, *, mtime: float = OLD) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        fh.write(os.urandom(min(size, 64)))
        fh.truncate(size)
    os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def platform(tmp_path: Path) -> FakePlatform:
    return FakePlatform(tmp_path / "home")


@pytest.fixture
def config() -> Config:
    # 1 KB limit keeps test files tiny.
    return Config(size_limit_mb=1 / 1024, settle_seconds=60, min_free_space_mb=0)


@pytest.fixture
def ledger(tmp_path: Path) -> Ledger:
    lg = Ledger(tmp_path / "ledger.sqlite3")
    yield lg
    lg.close()
