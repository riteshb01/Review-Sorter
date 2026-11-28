"""User configuration, loaded from a TOML file with safe defaults."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from review_sorter.models import Action
from review_sorter.utils import MB

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib


class ConfigError(ValueError):
    """Raised for a missing, malformed or invalid configuration value."""


DEFAULT_CONFIG_TOML = """\
# Review Sorter configuration.
# Delete a line to fall back to its default.

# Files and folders larger than this many megabytes are collected.
size_limit_mb = 500

# Skip anything modified within this many seconds (it may still be downloading).
settle_seconds = 60

# How often `review-sorter watch` and the scheduled task rescan.
watch_interval_minutes = 30

# Where to put the Review folder. Leave commented to use Desktop/Review.
# review_dir = "~/Desktop/Review"

# Which locations to scan, in addition to Downloads and Documents.
include_desktop = true
include_media_folders = true      # Movies/Videos, Music, Pictures
scan_external_drives = true

# What to do with large files on external drives: "copy" keeps the original
# on the drive (safe if you unplug it), "move" frees space on the drive.
external_drive_action = "copy"

# Windows only: also treat internal secondary disks (D:, E:) as external.
include_fixed_drives = false

# Extra folders to scan, and folders that must never be touched.
extra_folders = []
exclude = []

# Never let a copy leave less than this much free space on the destination disk.
min_free_space_mb = 2048

# Show a system notification after a run that collected something.
notifications = true
"""

_BOOL_KEYS = {
    "include_desktop",
    "include_media_folders",
    "scan_external_drives",
    "include_fixed_drives",
    "notifications",
}
_INT_KEYS = {"settle_seconds", "watch_interval_minutes", "min_free_space_mb"}
_FLOAT_KEYS = {"size_limit_mb"}
_PATH_LIST_KEYS = {"extra_folders", "exclude"}


def expand_path(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(value)))


@dataclass
class Config:
    size_limit_mb: float = 500
    settle_seconds: int = 60
    watch_interval_minutes: int = 30
    review_dir: Path | None = None
    include_desktop: bool = True
    include_media_folders: bool = True
    scan_external_drives: bool = True
    external_drive_action: Action = Action.COPY
    include_fixed_drives: bool = False
    extra_folders: list[Path] = field(default_factory=list)
    exclude: list[Path] = field(default_factory=list)
    min_free_space_mb: int = 2048
    notifications: bool = True

    @property
    def size_limit_bytes(self) -> int:
        return int(self.size_limit_mb * MB)

    @property
    def min_free_space_bytes(self) -> int:
        return int(self.min_free_space_mb * MB)

    def validate(self) -> None:
        if self.size_limit_mb <= 0:
            raise ConfigError("size_limit_mb must be greater than 0")
        if self.settle_seconds < 0:
            raise ConfigError("settle_seconds cannot be negative")
        if not 1 <= self.watch_interval_minutes <= 1439:
            raise ConfigError("watch_interval_minutes must be between 1 and 1439")
        if self.min_free_space_mb < 0:
            raise ConfigError("min_free_space_mb cannot be negative")

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Config:
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ConfigError(f"Unknown setting(s): {', '.join(unknown)}")
        kwargs = {key: _coerce(key, value) for key, value in data.items()}
        config = cls(**kwargs)
        config.validate()
        return config

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, Path):
                value = str(value)
            elif isinstance(value, list):
                value = [str(v) for v in value]
            elif isinstance(value, Action):
                value = value.value
            out[f.name] = value
        return out


def _coerce(key: str, value: Any) -> Any:
    if key in _BOOL_KEYS:
        if not isinstance(value, bool):
            raise ConfigError(f"{key} must be true or false")
        return value
    if key in _INT_KEYS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{key} must be a whole number")
        return value
    if key in _FLOAT_KEYS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{key} must be a number")
        return float(value)
    if key in _PATH_LIST_KEYS:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{key} must be a list of folder paths")
        return [expand_path(v) for v in value]
    if key == "review_dir":
        if not isinstance(value, str) or not value.strip():
            raise ConfigError("review_dir must be a folder path")
        return expand_path(value)
    if key == "external_drive_action":
        try:
            return Action(value)
        except ValueError:
            raise ConfigError('external_drive_action must be "copy" or "move"') from None
    raise ConfigError(f"Unknown setting: {key}")  # pragma: no cover


def load_config(path: Path) -> Config:
    """Load ``path``; a missing file means all defaults."""
    if not path.exists():
        return Config()
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"Could not read {path}: {exc}") from exc
    return Config.from_mapping(data)


def write_default_config(path: Path, *, overwrite: bool = False) -> bool:
    """Create a commented config file. Returns False if one already exists."""
    if path.exists() and not overwrite:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")
    return True
