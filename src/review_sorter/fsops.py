"""Low-level, verified file operations.

Every transfer follows the same rule: the original is only removed after a
complete copy exists at the destination and its size has been checked. A
half-finished copy is written under a temporary ``.rs-partial`` name so it can
never be mistaken for a finished one.
"""

from __future__ import annotations

import contextlib
import errno
import itertools
import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

PARTIAL_SUFFIX = ".rs-partial"
_WIN_ERROR_NOT_SAME_DEVICE = 17


class TransferError(Exception):
    """Base class for transfer failures."""


class InsufficientSpaceError(TransferError):
    pass


class VerificationError(TransferError):
    pass


class PartialMoveError(TransferError):
    """The copy succeeded but the original could not be removed."""


def dir_stats(path: Path) -> tuple[int, float]:
    """Return (total size in bytes, newest mtime) for a folder, ignoring symlinks."""
    total = 0
    newest = 0.0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            total += st.st_size
                            newest = max(newest, st.st_mtime)
                    except OSError:
                        continue
        except OSError:
            continue
    return total, newest


def path_size(path: Path, is_dir: bool) -> int:
    return dir_stats(path)[0] if is_dir else path.stat().st_size


def unique_target(dest_dir: Path, name: str) -> Path:
    """A path in ``dest_dir`` that does not exist yet: name, name (1), name (2)..."""

    def free(candidate: Path) -> bool:
        partial = candidate.with_name(candidate.name + PARTIAL_SUFFIX)
        return not candidate.exists() and not partial.exists()

    first = dest_dir / name
    if free(first):
        return first
    stem, suffix = os.path.splitext(name)
    for i in itertools.count(1):
        candidate = dest_dir / f"{stem} ({i}){suffix}"
        if free(candidate):
            return candidate
    raise AssertionError("unreachable")  # pragma: no cover


def ensure_free_space(dest_dir: Path, needed: int, reserve: int) -> None:
    free = shutil.disk_usage(dest_dir).free
    if free - needed < reserve:
        raise InsufficientSpaceError(
            f"Not enough free space in {dest_dir}: need {needed} bytes plus a "
            f"{reserve}-byte safety margin, {free} available"
        )


def _clear_readonly_and_retry(func: Callable[..., Any], path: str, _exc: Any) -> None:
    """rmtree error handler: Windows refuses to delete read-only files."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_path(path: Path, is_dir: bool) -> None:
    if is_dir:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_clear_readonly_and_retry)
        else:  # pragma: no cover
            shutil.rmtree(path, onerror=_clear_readonly_and_retry)
    else:
        try:
            path.unlink()
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)
            path.unlink()


def _discard(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    with contextlib.suppress(OSError):
        remove_path(path, path.is_dir() and not path.is_symlink())


def copy_verified(src: Path, dst: Path, is_dir: bool, reserve_bytes: int = 0) -> int:
    """Copy ``src`` to ``dst`` (which must not exist) and verify the size.

    Returns the number of bytes copied.
    """
    if dst.exists():
        raise FileExistsError(errno.EEXIST, "Destination already exists", str(dst))
    expected = path_size(src, is_dir)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ensure_free_space(dst.parent, expected, reserve_bytes)

    tmp = dst.with_name(dst.name + PARTIAL_SUFFIX)
    _discard(tmp)
    try:
        if is_dir:
            shutil.copytree(src, tmp, symlinks=True)
        else:
            shutil.copy2(src, tmp)
        actual = path_size(tmp, is_dir)
        if actual != expected:
            raise VerificationError(
                f"Copy of {src} is {actual} bytes, expected {expected}; original kept"
            )
        os.replace(tmp, dst)
    except BaseException:
        _discard(tmp)
        raise
    return expected


def _is_cross_device(exc: OSError) -> bool:
    return exc.errno == errno.EXDEV or getattr(exc, "winerror", None) == _WIN_ERROR_NOT_SAME_DEVICE


def move_path(src: Path, dst: Path, is_dir: bool, reserve_bytes: int = 0) -> None:
    """Move ``src`` to ``dst``.

    Uses an atomic rename on the same disk. Across disks it copies, verifies,
    and only then deletes the original.
    """
    if dst.exists():
        raise FileExistsError(errno.EEXIST, "Destination already exists", str(dst))
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(src, dst)
        return
    except OSError as exc:
        if not _is_cross_device(exc):
            raise

    copy_verified(src, dst, is_dir, reserve_bytes)
    try:
        remove_path(src, is_dir)
    except OSError as exc:
        raise PartialMoveError(
            f"Copied to {dst} but could not remove the original ({exc}); both copies kept"
        ) from exc
