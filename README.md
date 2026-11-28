# Review Sorter

**Find every file over 500 MB on your Mac or PC and gather it into one Desktop folder, with nothing deleted and every move undoable.**

![Review Sorter demo: scan, run, history and restore in a terminal](docs/demo.gif)

[![CI](https://github.com/riteshb01/Review-Sorter/actions/workflows/ci.yml/badge.svg)](https://github.com/riteshb01/Review-Sorter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Windows-lightgrey.svg)

```
Desktop/Review/
├── Internet Downloads/      big files downloaded from the web
├── Documents/               big files from Documents, Desktop, Movies, Music, Pictures
├── External Drives/
│   └── My USB/              copies of big files found on USB / external drives
└── READ ME.txt
```

## Quick start

Requires Python 3.10+. Copy and paste:

```bash
pipx install git+https://github.com/riteshb01/Review-Sorter.git
review-sorter scan
```

`scan` only previews; it changes nothing. When the list looks right:

```bash
review-sorter run                 # collect everything on the list
review-sorter history             # list what's in Review, with IDs
review-sorter restore 3 7         # put items 3 and 7 back where they came from
review-sorter restore --all       # undo everything still in Review
review-sorter schedule install    # run automatically in the background
review-sorter doctor              # check folders and permissions
```

<details>
<summary>Other ways to install</summary>

With pip:

```bash
python3 -m pip install --user git+https://github.com/riteshb01/Review-Sorter.git
```

From source:

```bash
git clone https://github.com/riteshb01/Review-Sorter.git
cd Review-Sorter
python3 -m pip install .
```

</details>

## What it collects — and what it leaves alone

| Scanned location | Rule |
| --- | --- |
| Downloads | Files and unzipped folders over 500 MB |
| Documents, Desktop, Movies/Videos, Music, Pictures | Files over 500 MB |
| USB & external drives | **Copied** (not moved) by default so unplugging the drive never loses anything |
| Anywhere | Files downloaded from the internet go into `Internet Downloads/` |

**Always skipped:**
- System and app folders, `.app` bundles, photo/video libraries, and VM images
- Code projects (`.git`, `package.json`, `pyproject.toml`, `node_modules`, virtualenvs)
- In-progress downloads and anything modified in the last 60 seconds
- Cloud-only iCloud and OneDrive files (won't trigger downloads)
- Read-only disks, installer `.dmg` volumes, network shares, and Time Machine backups
- Anything you previously restored

## Safety

- **No deletes, no overwrites.** Name clashes become `file (1).iso`.
- **Verified transfers.** Cross-disk moves verify the copy before removing the original, and never leave less than 2 GB free.
- **Full undo.** Every move is saved with its original path so `restore` puts it right back. Restoring to an unplugged drive fails safely instead of writing to the wrong disk.

## Automatic background runs

```bash
review-sorter schedule install --interval 60   # run every 60 minutes
review-sorter schedule status
review-sorter schedule remove
```

On **macOS**, grant Full Disk Access to the Python path shown by `review-sorter doctor` (**System Settings → Privacy & Security → Full Disk Access**) so background runs can read Desktop, Documents, and Downloads.

Prefer a foreground loop instead? Run `review-sorter watch` (Ctrl+C to stop).

## Configuration

```bash
review-sorter config init     # create a commented config.toml
review-sorter config path     # print config file path
review-sorter config show     # print active settings
```

| Setting | Default | Description |
| --- | --- | --- |
| `size_limit_mb` | `500` | Minimum size to collect |
| `review_dir` | `Desktop/Review` | Destination folder |
| `external_drive_action` | `"copy"` | `"copy"` keeps originals on external drives; `"move"` frees space |
| `scan_external_drives` | `true` | Include USB / external drives |
| `include_desktop`, `include_media_folders` | `true` | Scan Desktop and Movies/Music/Pictures |
| `include_fixed_drives` | `false` | Windows: also scan secondary internal drives (`D:`) |
| `extra_folders`, `exclude` | `[]` | Extra paths to scan or ignore |
| `settle_seconds` | `60` | Skip files modified within this window |
| `watch_interval_minutes` | `30` | Default interval for `watch` and `schedule` |
| `min_free_space_mb` | `2048` | Minimum free disk space to keep when copying |
| `notifications` | `true` | Show a desktop notification when items are collected |

## Contributing

Bug reports, ideas, and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
