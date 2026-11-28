from __future__ import annotations

from pathlib import Path

import pytest

from review_sorter.config import (
    DEFAULT_CONFIG_TOML,
    Config,
    ConfigError,
    load_config,
    write_default_config,
)
from review_sorter.ledger import SCHEMA_VERSION, EntryStatus, Ledger
from review_sorter.lock import AlreadyRunningError, InstanceLock
from review_sorter.models import Action


def test_missing_config_uses_defaults(tmp_path: Path) -> None:
    assert load_config(tmp_path / "none.toml") == Config()


def test_default_template_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    assert write_default_config(path)
    assert not write_default_config(path)
    assert load_config(path) == Config(watch_interval_minutes=30)
    assert "size_limit_mb" in DEFAULT_CONFIG_TOML


def test_config_values_are_parsed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what expanduser reads on Windows
    path = tmp_path / "c.toml"
    path.write_text(
        'size_limit_mb = 1000\nexternal_drive_action = "move"\n'
        'exclude = ["~/Movies/Projects"]\nreview_dir = "~/Big"\n'
    )
    cfg = load_config(path)
    assert cfg.size_limit_bytes == 1000 * 1024 * 1024
    assert cfg.external_drive_action is Action.MOVE
    assert cfg.exclude == [tmp_path / "Movies" / "Projects"]
    assert cfg.review_dir == tmp_path / "Big"


@pytest.mark.parametrize(
    "text",
    [
        "size_limt_mb = 1",  # typo
        "size_limit_mb = 0",
        "size_limit_mb = true",
        'external_drive_action = "delete"',
        "include_desktop = 1",
        "exclude = 'not a list'",
        "watch_interval_minutes = 5000",
        "this is not toml",
    ],
)
def test_invalid_config_is_rejected(tmp_path: Path, text: str) -> None:
    path = tmp_path / "c.toml"
    path.write_text(text)
    with pytest.raises(ConfigError):
        load_config(path)


def test_ledger_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "l.sqlite3"
    with Ledger(db) as ledger:
        entry_id = ledger.record(
            action=Action.MOVE,
            category="Documents",
            is_dir=False,
            size=10,
            original=Path("/a/b"),
            review=Path("/r/b"),
        )
        ledger.set_status(entry_id, EntryStatus.RESTORED)
    with Ledger(db) as ledger:  # survives reopening
        entry = ledger.get(entry_id)
        assert entry is not None and entry.status is EntryStatus.RESTORED
        assert ledger.restored_paths() == [Path("/a/b")]
        assert ledger.entries(EntryStatus.IN_REVIEW) == []


def test_ledger_rejects_newer_schema(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "l.sqlite3"
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(RuntimeError):
        Ledger(db)


def test_lock_is_exclusive(tmp_path: Path) -> None:
    path = tmp_path / "x.lock"
    with InstanceLock(path), pytest.raises(AlreadyRunningError), InstanceLock(path):
        pass
    with InstanceLock(path):  # released properly
        pass
