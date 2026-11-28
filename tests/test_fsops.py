from __future__ import annotations

import errno
from pathlib import Path

import pytest

from conftest import make_file
from review_sorter import fsops


def test_unique_target_adds_counter(tmp_path: Path) -> None:
    (tmp_path / "a.iso").touch()
    (tmp_path / "a (1).iso").touch()
    assert fsops.unique_target(tmp_path, "a.iso") == tmp_path / "a (2).iso"
    assert fsops.unique_target(tmp_path, "b.iso") == tmp_path / "b.iso"


def test_unique_target_respects_leftover_partials(tmp_path: Path) -> None:
    (tmp_path / ("a.iso" + fsops.PARTIAL_SUFFIX)).touch()
    assert fsops.unique_target(tmp_path, "a.iso") == tmp_path / "a (1).iso"


def test_copy_verified_file_and_dir(tmp_path: Path) -> None:
    f = make_file(tmp_path / "src" / "f.bin", 3000)
    make_file(tmp_path / "src" / "sub" / "g.bin", 2000)
    assert fsops.copy_verified(f, tmp_path / "out" / "f.bin", is_dir=False) == 3000
    assert fsops.copy_verified(tmp_path / "src", tmp_path / "out" / "dir", is_dir=True) == 5000
    assert f.exists()
    assert not list((tmp_path / "out").glob("*" + fsops.PARTIAL_SUFFIX))


def test_copy_refuses_when_space_is_short(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = make_file(tmp_path / "f.bin", 3000)
    from collections import namedtuple

    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(fsops.shutil, "disk_usage", lambda _p: usage(10_000, 6_500, 3_500))
    with pytest.raises(fsops.InsufficientSpaceError):
        fsops.copy_verified(f, tmp_path / "out.bin", is_dir=False, reserve_bytes=1000)
    assert not (tmp_path / "out.bin").exists()


def test_copy_failure_leaves_no_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = make_file(tmp_path / "f.bin", 3000)
    monkeypatch.setattr(
        fsops, "path_size", lambda p, d: 3000 if p == f else 1
    )  # simulate corrupt copy
    with pytest.raises(fsops.VerificationError):
        fsops.copy_verified(f, tmp_path / "out.bin", is_dir=False)
    assert not (tmp_path / "out.bin").exists()
    assert not (tmp_path / ("out.bin" + fsops.PARTIAL_SUFFIX)).exists()
    assert f.exists()


def test_move_same_device(tmp_path: Path) -> None:
    f = make_file(tmp_path / "f.bin", 3000)
    fsops.move_path(f, tmp_path / "x" / "f.bin", is_dir=False)
    assert not f.exists() and (tmp_path / "x" / "f.bin").stat().st_size == 3000


def test_move_cross_device_copies_then_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_rename(_a: object, _b: object) -> None:
        raise OSError(errno.EXDEV, "cross-device")

    monkeypatch.setattr(fsops.os, "rename", no_rename)
    d = tmp_path / "folder"
    make_file(d / "a.bin", 2000)
    fsops.move_path(d, tmp_path / "dest" / "folder", is_dir=True)
    assert not d.exists()
    assert (tmp_path / "dest" / "folder" / "a.bin").stat().st_size == 2000


def test_move_never_overwrites(tmp_path: Path) -> None:
    f = make_file(tmp_path / "f.bin", 10)
    existing = make_file(tmp_path / "g.bin", 10)
    with pytest.raises(FileExistsError):
        fsops.move_path(f, existing, is_dir=False)
    assert f.exists()


def test_partial_move_keeps_both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        fsops.os, "rename", lambda *_: (_ for _ in ()).throw(OSError(errno.EXDEV, "x"))
    )

    def locked(_p: Path, _d: bool) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(fsops, "remove_path", locked)
    f = make_file(tmp_path / "f.bin", 2000)
    with pytest.raises(fsops.PartialMoveError):
        fsops.move_path(f, tmp_path / "out.bin", is_dir=False)
    assert f.exists() and (tmp_path / "out.bin").exists()
