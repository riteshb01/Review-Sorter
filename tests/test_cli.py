from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import FakePlatform, make_file
from review_sorter.cli import ExitCode, main


@pytest.fixture
def cli(platform: FakePlatform, tmp_path: Path):  # type: ignore[no-untyped-def]
    cfg = tmp_path / "config.toml"
    cfg.write_text("size_limit_mb = 0.001\nmin_free_space_mb = 0\n")

    def run(*argv: str) -> int:
        return main(["--config", str(cfg), *argv], platform_factory=lambda: platform)

    return run


def test_scan_json(cli, platform: FakePlatform, capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    make_file(platform.downloads_dir() / "big.iso", 5000)
    assert cli("scan", "--json") == ExitCode.OK
    data = json.loads(capsys.readouterr().out)
    assert data["candidates"][0]["destination"] == "Internet Downloads"
    assert (platform.downloads_dir() / "big.iso").exists()


def test_run_history_restore_flow(
    cli, platform: FakePlatform, capsys: pytest.CaptureFixture[str]
) -> None:  # type: ignore[no-untyped-def]
    f = make_file(platform.downloads_dir() / "big.iso", 5000)
    assert cli("run") == ExitCode.OK
    assert not f.exists()
    assert platform.notifications

    capsys.readouterr()
    assert cli("history", "--json") == ExitCode.OK
    entries = json.loads(capsys.readouterr().out)
    assert len(entries) == 1

    assert cli("restore", str(entries[0]["id"])) == ExitCode.OK
    assert f.exists()


def test_restore_requires_ids(cli) -> None:  # type: ignore[no-untyped-def]
    assert cli("restore") == ExitCode.USAGE_ERROR


def test_bad_config_exits_with_usage_error(platform: FakePlatform, tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("size_limit_mb = -5")
    assert main(["--config", str(bad), "scan"], platform_factory=lambda: platform) == 2


def test_doctor_and_config(cli, capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    assert cli("doctor") == ExitCode.OK
    assert "Review folder" in capsys.readouterr().out
    assert cli("config", "show") == ExitCode.OK
    assert "size_limit_mb = 0.001" in capsys.readouterr().out
