"""macOS support.

- External drives: local, writable volumes under /Volumes. Mounted installer
  disk images (read-only), network shares and Time Machine disks are skipped.
- Internet downloads: files carrying the ``com.apple.quarantine`` or
  ``kMDItemWhereFroms`` extended attribute (set by browsers, Mail, AirDrop).
- iCloud: "dataless" files that live only in iCloud are skipped so a scan
  never triggers a download.
- Scheduling: a per-user LaunchAgent.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import plistlib
import re
import subprocess
from pathlib import Path

from review_sorter import APP_NAME
from review_sorter.platforms.base import Platform, SchedulerError, Volume

log = logging.getLogger(__name__)

LAUNCH_AGENT_LABEL = "com.reviewsorter.agent"
_SF_DATALESS = 0x40000000  # <sys/stat.h>: file content lives in the cloud
_XATTR_NOFOLLOW = 0x0001
_INTERNET_XATTRS = (b"com.apple.quarantine", b"com.apple.metadata:kMDItemWhereFroms")
_MOUNT_LINE = re.compile(r"^(?P<dev>.+?) on (?P<mount>.+) \((?P<opts>[^)]*)\)$")
_NETWORK_FS = {"smbfs", "afpfs", "nfs", "webdav", "ftp", "autofs", "devfs"}


class MacOSPlatform(Platform):
    name = "macOS"

    def __init__(self, home: Path | None = None) -> None:
        super().__init__(home)
        self._libc: ctypes.CDLL | None = None
        self._libc_loaded = False

    # -- folders -----------------------------------------------------------
    def desktop_dir(self) -> Path:
        return self.home / "Desktop"

    def downloads_dir(self) -> Path:
        return self.home / "Downloads"

    def documents_dir(self) -> Path:
        return self.home / "Documents"

    def media_dirs(self) -> list[Path]:
        return [self.home / "Movies", self.home / "Music", self.home / "Pictures"]

    def config_dir(self) -> Path:
        return self.home / "Library" / "Application Support" / APP_NAME

    def data_dir(self) -> Path:
        return self.config_dir()

    def log_dir(self) -> Path:
        return self.home / "Library" / "Logs" / APP_NAME

    def protected_roots(self) -> list[Path]:
        return [
            self.home / "Library",
            Path("/System"),
            Path("/Library"),
            Path("/Applications"),
            Path("/private"),
        ]

    # -- external drives ---------------------------------------------------
    def _mount_table(self) -> dict[str, tuple[str, set[str]]]:
        """Map mount point -> (filesystem type, options) from `mount`."""
        try:
            out = subprocess.run(
                ["/sbin/mount"], capture_output=True, text=True, timeout=10, check=True
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("mount failed: %s", exc)
            return {}
        table: dict[str, tuple[str, set[str]]] = {}
        for line in out.splitlines():
            match = _MOUNT_LINE.match(line.strip())
            if not match:
                continue
            opts = [o.strip() for o in match["opts"].split(",")]
            table[match["mount"]] = (opts[0] if opts else "", set(opts[1:]))
        return table

    @staticmethod
    def _is_time_machine(volume: Path) -> bool:
        return (
            (volume / "Backups.backupdb").exists()
            or volume.name.startswith("com.apple.TimeMachine")
            or any(volume.glob("*.previous"))
        )

    def external_volumes(self, *, include_fixed_drives: bool = False) -> list[Volume]:
        volumes_root = Path("/Volumes")
        if not volumes_root.is_dir():
            return []
        mounts = self._mount_table()
        found: list[Volume] = []
        for entry in sorted(volumes_root.iterdir()):
            try:
                # The startup disk appears here as a symlink to "/".
                if entry.is_symlink() or entry.name.startswith("."):
                    continue
                if not os.path.ismount(entry):
                    continue
                info = mounts.get(str(entry))
                if info is not None:
                    fstype, opts = info
                    if fstype in _NETWORK_FS or "local" not in opts or "read-only" in opts:
                        continue
                elif os.statvfs(entry).f_flag & os.ST_RDONLY:  # type: ignore[attr-defined,unused-ignore]
                    continue
                if self._is_time_machine(entry):
                    continue
                found.append(Volume(entry, entry.name))
            except OSError as exc:
                log.debug("Skipping volume %s: %s", entry, exc)
        return found

    # -- file metadata -----------------------------------------------------
    def _load_libc(self) -> ctypes.CDLL | None:
        if not self._libc_loaded:
            self._libc_loaded = True
            try:
                libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.dylib", use_errno=True)
                libc.getxattr.argtypes = [
                    ctypes.c_char_p,
                    ctypes.c_char_p,
                    ctypes.c_void_p,
                    ctypes.c_size_t,
                    ctypes.c_uint32,
                    ctypes.c_int,
                ]
                libc.getxattr.restype = ctypes.c_ssize_t
                self._libc = libc
            except (OSError, AttributeError) as exc:
                log.debug("libc unavailable: %s", exc)
        return self._libc

    def is_internet_download(self, path: Path) -> bool:
        libc = self._load_libc()
        if libc is None:
            return False
        raw = os.fsencode(path)
        return any(
            libc.getxattr(raw, attr, None, 0, 0, _XATTR_NOFOLLOW) >= 0 for attr in _INTERNET_XATTRS
        )

    def is_cloud_placeholder(self, path: Path, st: os.stat_result) -> bool:
        return bool(getattr(st, "st_flags", 0) & _SF_DATALESS)

    # -- notifications -----------------------------------------------------
    def notify(self, title: str, message: str) -> None:
        def esc(text: str) -> str:
            return text.replace("\\", "\\\\").replace('"', '\\"')

        script = f'display notification "{esc(message)}" with title "{esc(title)}"'
        try:
            subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("Notification failed: %s", exc)

    # -- scheduling (launchd) ------------------------------------------------
    @property
    def _plist_path(self) -> Path:
        return self.home / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"

    @staticmethod
    def _domain() -> str:
        return f"gui/{os.getuid()}"  # type: ignore[attr-defined,unused-ignore]

    def install_schedule(self, interval_minutes: int, command: list[str]) -> str:
        self.log_dir().mkdir(parents=True, exist_ok=True)
        plist = {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": command,
            "StartInterval": interval_minutes * 60,
            "RunAtLoad": True,
            "ProcessType": "Background",
            "LowPriorityIO": True,
            "Nice": 10,
            "StandardOutPath": str(self.log_dir() / "agent.out.log"),
            "StandardErrorPath": str(self.log_dir() / "agent.err.log"),
        }
        self._plist_path.parent.mkdir(parents=True, exist_ok=True)
        with self._plist_path.open("wb") as fh:
            plistlib.dump(plist, fh)

        # Replace any previous version of the agent.
        subprocess.run(
            ["launchctl", "bootout", f"{self._domain()}/{LAUNCH_AGENT_LABEL}"], capture_output=True
        )
        result = subprocess.run(
            ["launchctl", "bootstrap", self._domain(), str(self._plist_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise SchedulerError(f"launchctl bootstrap failed: {result.stderr.strip()}")
        return (
            f"Installed LaunchAgent {LAUNCH_AGENT_LABEL} (every {interval_minutes} min).\n"
            "macOS protects Desktop, Documents and Downloads. If scheduled runs log\n"
            "'Operation not permitted', open System Settings > Privacy & Security >\n"
            f"Full Disk Access and add: {command[0]}"
        )

    def uninstall_schedule(self) -> str:
        subprocess.run(
            ["launchctl", "bootout", f"{self._domain()}/{LAUNCH_AGENT_LABEL}"], capture_output=True
        )
        if self._plist_path.exists():
            self._plist_path.unlink()
            return f"Removed LaunchAgent {LAUNCH_AGENT_LABEL}."
        return "No schedule was installed."

    def schedule_installed(self) -> bool:
        return self._plist_path.exists()
