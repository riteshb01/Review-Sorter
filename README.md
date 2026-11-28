# Review Sorter

**Find every file over 500 MB on your Mac or PC and gather it into one Desktop folder, with nothing deleted and every move undoable.**

![Review Sorter demo: scan, run, history and restore in a terminal](docs/demo.gif)

[![CI](https://github.com/riteshb01/Review-Sorter/actions/workflows/ci.yml/badge.svg)](https://github.com/riteshb01/Review-Sorter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Windows-lightgrey.svg)

Large files pile up quietly: installers in Downloads, old backups in Documents,
video exports on the Desktop, footage on a USB stick. Review Sorter finds anything
over 500 MB and gathers it into one **Review** folder on your Desktop so you can
decide what to keep. Nothing is ever deleted, and every move can be undone.

```
Desktop/Review/
├── Internet Downloads/      big files you downloaded from the web
├── Documents/               big files from Documents, Desktop, Movies, Music, Pictures
├── External Drives/
│   └── My USB/              copies of big files found on external drives
└── READ ME.txt
```

Built for **macOS** and **Windows**. Pure Python standard library, no runtime
dependencies on Python 3.11+.

## Quick start

Requires Python 3.10 or newer. Copy and paste:

```bash
pipx install git+https://github.com/riteshb01/Review-Sorter.git
review-sorter scan
```

`scan` only reports; it never changes anything. When the list looks right:

```bash
review-sorter run                 # collect everything on the list
review-sorter history             # list what's in Review, with IDs
review-sorter restore 3 7         # put items 3 and 7 back where they came from
review-sorter restore --all       # undo everything still in Review
review-sorter schedule install    # run automatically in the background
review-sorter doctor              # check folders and permissions
```

<details>
<summary>No pipx? Other ways to install</summary>

With plain pip:

```bash
python3 -m pip install --user git+https://github.com/riteshb01/Review-Sorter.git
```

From a local clone:

```bash
git clone https://github.com/riteshb01/Review-Sorter.git
cd Review-Sorter
python3 -m pip install .
```

Get pipx with `brew install pipx` (macOS) or `py -m pip install --user pipx` (Windows),
then run `pipx ensurepath`.

</details>

## What gets collected

| Location | Rule |
| --- | --- |
| Downloads | Files over the limit, plus whole top-level folders over the limit (e.g. an unzipped archive) |
| Documents, Desktop, Movies/Videos, Music, Pictures | Files over the limit |
| External drives | Files and top-level folders over the limit. **Copied** by default so nothing is lost if you unplug the drive |
| Any folder | A file marked by the OS as downloaded from the internet goes to `Internet Downloads`, wherever it was found |

Internet origin comes from the OS: the `com.apple.quarantine` / `kMDItemWhereFroms`
attributes on macOS, and the Mark-of-the-Web `Zone.Identifier` stream on Windows.

## What is never touched

- OS and application locations: `~/Library`, `/System`, `/Applications`,
  `C:\Windows`, `Program Files`, `AppData`, `ProgramData`
- App bundles and libraries: `.app`, `.photoslibrary`, `.fcpbundle`, VM images, and so on
- Code projects: any folder with `.git`, `package.json`, `pyproject.toml`, etc.,
  plus `node_modules` and virtual environments
- Hidden files, Office lock files (`~$...`)
- Downloads still in progress (`.crdownload`, `.part`, `.download`, ...) and anything
  modified in the last 60 seconds
- iCloud and OneDrive **online-only** files (reading them would start a download)
- Read-only volumes (mounted installer `.dmg` files), network shares, Time Machine disks,
  optical and network drives on Windows
- Anything you previously restored: putting it back tells Review Sorter you want to keep it

## Safety guarantees

- **No deletes, no overwrites.** Name clashes become `file (1).iso`.
- **Verified transfers.** Moves on the same disk are atomic renames. Across disks the
  file is copied under a temporary `.rs-partial` name, its size is checked, and only
  then is the original removed. If the original can't be removed, both are kept and
  you are told.
- **Free-space guard.** A copy never leaves less than 2 GB (configurable) free.
- **Full undo.** Every item is recorded in a local SQLite ledger with its original path.
- **One run at a time.** An OS file lock stops a scheduled run and a manual run overlapping.
- **Unplugged drives.** Restoring to a drive that isn't connected fails cleanly instead of
  recreating folders on the wrong disk.

## Configuration

```bash
review-sorter config init     # write a commented config file
review-sorter config path     # where it lives
review-sorter config show     # effective settings
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `size_limit_mb` | `500` | Collect items larger than this |
| `settle_seconds` | `60` | Skip items modified more recently than this |
| `watch_interval_minutes` | `30` | Interval for `watch` and the background schedule |
| `review_dir` | `Desktop/Review` | Where collected items go |
| `include_desktop`, `include_media_folders` | `true` | Extra locations to scan |
| `scan_external_drives` | `true` | Scan USB / external drives |
| `external_drive_action` | `"copy"` | `"copy"` keeps the original on the drive, `"move"` frees space on it |
| `include_fixed_drives` | `false` | Windows: treat internal secondary disks (`D:`) as external |
| `extra_folders`, `exclude` | `[]` | Additional folders to scan / never touch |
| `min_free_space_mb` | `2048` | Free-space safety margin for copies |
| `notifications` | `true` | Desktop notification after a run that collected something |

Config file location: `~/Library/Application Support/ReviewSorter/config.toml` on macOS,
`%APPDATA%\ReviewSorter\config.toml` on Windows.

## Running in the background

```bash
review-sorter schedule install --interval 60
review-sorter schedule status
review-sorter schedule remove
```

- **macOS** installs a per-user LaunchAgent (`~/Library/LaunchAgents/com.reviewsorter.agent.plist`).
  macOS privacy protection blocks background processes from Desktop, Documents and
  Downloads until you allow it: open **System Settings → Privacy & Security → Full Disk
  Access** and add the Python executable shown by `review-sorter doctor`.
- **Windows** creates a Task Scheduler task named `ReviewSorter`, run with `pythonw` so no
  console window appears.

`review-sorter watch` is the foreground alternative: it rescans on an interval until you press Ctrl+C.

## Files it creates

| | macOS | Windows |
| --- | --- | --- |
| Config | `~/Library/Application Support/ReviewSorter/` | `%APPDATA%\ReviewSorter\` |
| Ledger + lock | `~/Library/Application Support/ReviewSorter/` | `%LOCALAPPDATA%\ReviewSorter\` |
| Logs (rotated, 5 × 1 MB) | `~/Library/Logs/ReviewSorter/` | `%LOCALAPPDATA%\ReviewSorter\Logs\` |

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Finished, but some items failed (details printed and logged) |
| 2 | Bad arguments or invalid config |
| 3 | Another run is already in progress |
| 130 | Interrupted |

`scan --json` and `history --json` give machine-readable output for scripting.

## Architecture

```
src/review_sorter/
├── cli.py              argparse commands; the only place that prints or exits
├── output.py           text / JSON rendering
├── engine.py           orchestration: scan → transfer → record; restore
├── scanner.py          walks sources with os.scandir, returns Candidates
├── rules.py            what may and may not be touched
├── fsops.py            verified copy / move / remove primitives
├── ledger.py           SQLite undo log with schema versioning
├── config.py           TOML config with strict validation
├── lock.py             single-instance OS file lock
├── logging_setup.py    rotating file log + console
├── models.py           Source, Candidate, Category, Action
└── platforms/
    ├── base.py         the Platform interface
    ├── macos.py        /Volumes + mount table, xattrs, SF_DATALESS, launchd, osascript
    ├── windows.py      Known Folders, drive bus type, Zone.Identifier, placeholders, schtasks
    └── generic.py      Linux fallback for development and CI
```

The engine never touches the OS directly; everything OS-specific goes through
`Platform`. Tests use a `FakePlatform` rooted in a temp folder, so the full flow is
tested on every OS without touching your real files.

## Development

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest --cov
ruff check src tests && ruff format --check src tests
mypy --platform darwin && mypy --platform win32
```

CI runs the suite on macOS, Windows and Ubuntu for Python 3.10 to 3.13.

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md)
for setup and the checks to run, and [SECURITY.md](SECURITY.md) for reporting security problems privately.

## License

[MIT](LICENSE). Use it, change it, ship it.
