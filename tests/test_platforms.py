"""OS-specific parsing logic that can be exercised on any machine."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from review_sorter.platforms import get_platform
from review_sorter.platforms.macos import MacOSPlatform
from review_sorter.platforms.windows import WindowsPlatform


def test_get_platform_matches_os() -> None:
    expected = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Generic POSIX")
    assert get_platform().name == expected


MOUNT_OUTPUT = """\
/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)
/dev/disk3s5 on /System/Volumes/Data (apfs, local, journaled, nobrowse, protect)
/dev/disk4s1 on /Volumes/My USB (msdos, local, nodev, nosuid, noowners, noatime, fskit)
/dev/disk5s1 on /Volumes/Installer (hfs, local, nodev, nosuid, read-only, journaled)
//user@nas/share on /Volumes/share (smbfs, nodev, nosuid, mounted by user)
"""


def test_macos_mount_table(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import review_sorter.platforms.macos as macos

    monkeypatch.setattr(
        macos.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=MOUNT_OUTPUT)
    )
    table = MacOSPlatform(tmp_path)._mount_table()
    assert table["/Volumes/My USB"][0] == "msdos"
    assert "local" in table["/Volumes/My USB"][1]
    assert "read-only" in table["/Volumes/Installer"][1]
    assert "local" not in table["/Volumes/share"][1]


def test_macos_mount_failure_is_harmless(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import review_sorter.platforms.macos as macos

    def boom(*_a: object, **_k: object) -> None:
        raise subprocess.SubprocessError("no mount")

    monkeypatch.setattr(macos.subprocess, "run", boom)
    assert MacOSPlatform(tmp_path)._mount_table() == {}


def test_macos_dataless_flag(tmp_path: Path) -> None:
    plat = MacOSPlatform(tmp_path)
    assert plat.is_cloud_placeholder(tmp_path, SimpleNamespace(st_flags=0x40000000))  # type: ignore[arg-type]
    assert not plat.is_cloud_placeholder(tmp_path, SimpleNamespace(st_flags=0))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://example.com/x.iso\r\n", True),
        ("[ZoneTransfer]\r\nZoneId=1\r\n", False),  # intranet
        ("[ZoneTransfer]\r\nZoneId=4\r\n", True),
        (None, False),  # no Mark-of-the-Web
    ],
)
def test_windows_mark_of_the_web(tmp_path: Path, content: str | None, expected: bool) -> None:
    target = tmp_path / "file.iso"
    target.write_bytes(b"x")
    if content is not None:
        # On Windows this writes the alternate data stream; elsewhere a sibling file.
        with open(f"{target}:Zone.Identifier", "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
    assert WindowsPlatform(tmp_path).is_internet_download(target) is expected


def test_windows_placeholder_attributes(tmp_path: Path) -> None:
    plat = WindowsPlatform(tmp_path)
    online_only = SimpleNamespace(st_file_attributes=0x00400000)
    local = SimpleNamespace(st_file_attributes=0x20)
    assert plat.is_cloud_placeholder(tmp_path, online_only)  # type: ignore[arg-type]
    assert not plat.is_cloud_placeholder(tmp_path, local)  # type: ignore[arg-type]


def test_windows_scheduled_command_prefers_pythonw(tmp_path: Path) -> None:
    cmd = WindowsPlatform(tmp_path).scheduled_command()
    assert cmd[1:] == ["-m", "review_sorter", "run", "--quiet"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows API")
def test_windows_known_folders_exist() -> None:
    plat = WindowsPlatform()
    assert plat.desktop_dir().is_dir()
    assert os.path.isabs(plat.downloads_dir())
    plat.external_volumes()  # must not raise


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS API")
def test_macos_live_checks(tmp_path: Path) -> None:
    plat = MacOSPlatform()
    f = tmp_path / "f"
    f.write_bytes(b"x")
    assert plat.is_internet_download(f) is False
    subprocess.run(["xattr", "-w", "com.apple.quarantine", "0081;0;Safari;", str(f)], check=True)
    assert plat.is_internet_download(f) is True
    plat.external_volumes()  # must not raise
