"""Windows support.

- Folders: resolved with SHGetKnownFolderPath, so OneDrive-redirected and
  relocated Desktop/Documents/Downloads folders are found correctly.
- External drives: removable drives, plus fixed drives connected over USB,
  FireWire or SD (queried with IOCTL_STORAGE_QUERY_PROPERTY). Network drives,
  optical drives and the system drive are skipped.
- Internet downloads: files with a Mark-of-the-Web ``Zone.Identifier`` stream
  whose ZoneId is 3 (Internet) or higher.
- OneDrive: online-only placeholder files are skipped so a scan never
  triggers a download.
- Scheduling: a Task Scheduler task run with pythonw (no console window).
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from review_sorter import APP_NAME
from review_sorter.platforms.base import Platform, SchedulerError, Volume

log = logging.getLogger(__name__)

TASK_NAME = APP_NAME
_CREATE_NO_WINDOW = 0x08000000

# Known folder IDs (KNOWNFOLDERID).
_FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
_FOLDERID_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"
_FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"
_FOLDERID_VIDEOS = "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"
_FOLDERID_MUSIC = "{4BD8D571-6D19-48D3-BE97-422220080E43}"
_FOLDERID_PICTURES = "{33E28130-4E1E-4676-835A-98395C3BC3BB}"

# GetDriveTypeW
_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3

# STORAGE_BUS_TYPE values for externally attached disks.
_EXTERNAL_BUS_TYPES = {4, 7, 12, 13}  # 1394, USB, SD, MMC
_IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400

# File attributes marking cloud placeholders (OneDrive "online-only").
_FILE_ATTRIBUTE_OFFLINE = 0x00001000
_FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
_PLACEHOLDER_MASK = (
    _FILE_ATTRIBUTE_OFFLINE | _FILE_ATTRIBUTE_RECALL_ON_OPEN | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, text: str) -> _GUID:
        u = uuid.UUID(text)
        guid = cls()
        guid.Data1, guid.Data2, guid.Data3 = u.fields[0], u.fields[1], u.fields[2]
        for i, byte in enumerate(u.bytes[8:]):
            guid.Data4[i] = byte
        return guid


class _STORAGE_PROPERTY_QUERY(ctypes.Structure):
    _fields_ = [
        ("PropertyId", ctypes.c_uint32),  # StorageDeviceProperty = 0
        ("QueryType", ctypes.c_uint32),  # PropertyStandardQuery = 0
        ("AdditionalParameters", ctypes.c_ubyte * 1),
    ]


class _STORAGE_DEVICE_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("Version", ctypes.c_uint32),
        ("Size", ctypes.c_uint32),
        ("DeviceType", ctypes.c_ubyte),
        ("DeviceTypeModifier", ctypes.c_ubyte),
        ("RemovableMedia", ctypes.c_ubyte),
        ("CommandQueueing", ctypes.c_ubyte),
        ("VendorIdOffset", ctypes.c_uint32),
        ("ProductIdOffset", ctypes.c_uint32),
        ("ProductRevisionOffset", ctypes.c_uint32),
        ("SerialNumberOffset", ctypes.c_uint32),
        ("BusType", ctypes.c_uint32),
        ("RawPropertiesLength", ctypes.c_uint32),
        ("RawDeviceProperties", ctypes.c_ubyte * 1),
    ]


def _windll(name: str) -> Any:
    return ctypes.WinDLL(name, use_last_error=True)  # type: ignore[attr-defined,unused-ignore]


def _known_folder(folder_id: str, fallback: Path) -> Path:
    try:
        shell32 = _windll("shell32")
        ole32 = _windll("ole32")
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None

        guid = _GUID.from_string(folder_id)
        ptr = ctypes.c_void_p()
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(ptr)) != 0:
            return fallback
        try:
            return Path(ctypes.wstring_at(ptr.value)) if ptr.value else fallback
        finally:
            ole32.CoTaskMemFree(ptr)
    except (OSError, AttributeError, ValueError) as exc:
        log.debug("SHGetKnownFolderPath(%s) failed: %s", folder_id, exc)
        return fallback


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


class WindowsPlatform(Platform):
    name = "Windows"

    # -- folders -----------------------------------------------------------
    def desktop_dir(self) -> Path:
        return _known_folder(_FOLDERID_DESKTOP, self.home / "Desktop")

    def downloads_dir(self) -> Path:
        return _known_folder(_FOLDERID_DOWNLOADS, self.home / "Downloads")

    def documents_dir(self) -> Path:
        return _known_folder(_FOLDERID_DOCUMENTS, self.home / "Documents")

    def media_dirs(self) -> list[Path]:
        return [
            _known_folder(_FOLDERID_VIDEOS, self.home / "Videos"),
            _known_folder(_FOLDERID_MUSIC, self.home / "Music"),
            _known_folder(_FOLDERID_PICTURES, self.home / "Pictures"),
        ]

    def config_dir(self) -> Path:
        base = _env_path("APPDATA") or self.home / "AppData" / "Roaming"
        return base / APP_NAME

    def data_dir(self) -> Path:
        base = _env_path("LOCALAPPDATA") or self.home / "AppData" / "Local"
        return base / APP_NAME

    def log_dir(self) -> Path:
        return self.data_dir() / "Logs"

    def protected_roots(self) -> list[Path]:
        names = (
            "WINDIR",
            "ProgramFiles",
            "ProgramFiles(x86)",
            "ProgramData",
            "APPDATA",
            "LOCALAPPDATA",
        )
        return [p for p in (_env_path(n) for n in names) if p is not None]

    # -- external drives ---------------------------------------------------
    @staticmethod
    def _bus_type(root: str) -> int | None:
        kernel32 = _windll("kernel32")
        kernel32.CreateFileW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.DeviceIoControl.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
        ]
        kernel32.DeviceIoControl.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        device = "\\\\.\\" + root.rstrip("\\")  # \\.\E:
        handle = kernel32.CreateFileW(device, 0, 0x1 | 0x2, None, 3, 0, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            query = _STORAGE_PROPERTY_QUERY(0, 0)
            buffer = ctypes.create_string_buffer(1024)
            returned = ctypes.c_uint32(0)
            ok = kernel32.DeviceIoControl(
                handle,
                _IOCTL_STORAGE_QUERY_PROPERTY,
                ctypes.byref(query),
                ctypes.sizeof(query),
                buffer,
                ctypes.sizeof(buffer),
                ctypes.byref(returned),
                None,
            )
            if not ok:
                return None
            return int(_STORAGE_DEVICE_DESCRIPTOR.from_buffer(buffer).BusType)
        finally:
            kernel32.CloseHandle(handle)

    @staticmethod
    def _volume_label(root: str) -> str:
        kernel32 = _windll("kernel32")
        buf = ctypes.create_unicode_buffer(261)
        if (
            kernel32.GetVolumeInformationW(
                ctypes.c_wchar_p(root), buf, 261, None, None, None, None, 0
            )
            and buf.value
        ):
            return f"{buf.value} ({root[:2]})"
        return f"Drive {root[0]}"

    def external_volumes(self, *, include_fixed_drives: bool = False) -> list[Volume]:
        try:
            kernel32 = _windll("kernel32")
            mask = kernel32.GetLogicalDrives()
        except (OSError, AttributeError) as exc:
            log.debug("GetLogicalDrives failed: %s", exc)
            return []
        system_drive = os.environ.get("SYSTEMDRIVE", "C:").upper().rstrip("\\")
        volumes: list[Volume] = []
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f"{chr(65 + i)}:\\"
            if root[:2].upper() == system_drive:
                continue
            try:
                kind = kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
                if kind == _DRIVE_REMOVABLE:
                    external = True
                elif kind == _DRIVE_FIXED:
                    external = include_fixed_drives or self._bus_type(root) in _EXTERNAL_BUS_TYPES
                else:
                    external = False  # network, optical, RAM disk
                if external and os.path.isdir(root):
                    volumes.append(Volume(Path(root), self._volume_label(root)))
            except OSError as exc:
                log.debug("Skipping drive %s: %s", root, exc)
        return volumes

    # -- file metadata -----------------------------------------------------
    def is_internet_download(self, path: Path) -> bool:
        try:
            with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            return False
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() == "zoneid":
                try:
                    return int(value.strip()) >= 3
                except ValueError:
                    return True
        return True

    def is_cloud_placeholder(self, path: Path, st: os.stat_result) -> bool:
        return bool(getattr(st, "st_file_attributes", 0) & _PLACEHOLDER_MASK)

    # -- notifications -----------------------------------------------------
    def notify(self, title: str, message: str) -> None:
        def ps(text: str) -> str:
            return "'" + text.replace("'", "''") + "'"

        script = (
            "Add-Type -AssemblyName System.Windows.Forms, System.Drawing;"
            "$n = New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon = [System.Drawing.SystemIcons]::Information;"
            f"$n.BalloonTipTitle = {ps(title)};"
            f"$n.BalloonTipText = {ps(message)};"
            "$n.Visible = $true; $n.ShowBalloonTip(10000);"
            "Start-Sleep -Seconds 8; $n.Dispose()"
        )
        try:
            subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    script,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
            )
        except OSError as exc:
            log.debug("Notification failed: %s", exc)

    # -- scheduling (Task Scheduler) ---------------------------------------
    def scheduled_command(self) -> list[str]:
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        runner = pythonw if pythonw.exists() else exe
        return [str(runner), "-m", "review_sorter", "run", "--quiet"]

    @staticmethod
    def _schtasks(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["schtasks", *args], capture_output=True, text=True, creationflags=_CREATE_NO_WINDOW
        )

    def install_schedule(self, interval_minutes: int, command: list[str]) -> str:
        task_run = subprocess.list2cmdline(command)
        if len(task_run) > 261:
            raise SchedulerError(
                "The Python path is too long for Task Scheduler (261 character limit). "
                "Install Review Sorter with pipx or in a shorter path."
            )
        result = self._schtasks(
            "/Create",
            "/TN",
            TASK_NAME,
            "/TR",
            task_run,
            "/SC",
            "MINUTE",
            "/MO",
            str(interval_minutes),
            "/F",
        )
        if result.returncode != 0:
            raise SchedulerError(f"schtasks failed: {(result.stderr or result.stdout).strip()}")
        return f"Created scheduled task '{TASK_NAME}' (every {interval_minutes} min)."

    def uninstall_schedule(self) -> str:
        result = self._schtasks("/Delete", "/TN", TASK_NAME, "/F")
        if result.returncode != 0:
            return "No schedule was installed."
        return f"Removed scheduled task '{TASK_NAME}'."

    def schedule_installed(self) -> bool:
        return self._schtasks("/Query", "/TN", TASK_NAME).returncode == 0
