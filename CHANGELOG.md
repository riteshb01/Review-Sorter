# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Contributing guide, security policy, and issue and pull request templates.

## [1.0.0] - 2026-11-23

### Added
- `scan`, `run`, `watch`, `restore`, `history`, `config`, `schedule` and `doctor` commands.
- macOS support: external volume detection from the mount table, quarantine-based
  internet-download detection, iCloud dataless-file skipping, LaunchAgent scheduling,
  native notifications.
- Windows support: Known Folder resolution (OneDrive-aware), USB/SD drive detection by
  bus type, Mark-of-the-Web detection, OneDrive placeholder skipping, Task Scheduler
  integration, balloon notifications.
- Verified cross-disk transfers, free-space guard, collision-safe naming.
- SQLite undo ledger; restored items are never collected again.
- TOML configuration with strict validation.
- Single-instance locking and rotating logs.
