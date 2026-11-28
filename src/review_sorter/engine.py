"""Orchestrates scanning, transferring, recording and restoring.

The engine has no user interface; the CLI (or any future GUI) drives it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from review_sorter import fsops
from review_sorter.config import Config
from review_sorter.ledger import EntryStatus, Ledger, LedgerEntry
from review_sorter.models import Action, Candidate, Category, Source
from review_sorter.platforms.base import Platform
from review_sorter.rules import Rules
from review_sorter.scanner import Scanner, ScanReport
from review_sorter.utils import path_key

log = logging.getLogger(__name__)

REVIEW_README = """\
Review Sorter put large files here so you can decide what to keep.

  Internet Downloads/  big files you downloaded
  Documents/           big files from Documents, Desktop, Movies, Music, Pictures
  External Drives/     copies of big files found on USB / external drives

Delete what you don't need. To put something back where it came from, run:

    review-sorter history
    review-sorter restore <ID>

Items you restore are remembered and won't be collected again.
"""


@dataclass
class TransferOutcome:
    candidate: Candidate
    action: Action
    destination: Path | None
    error: str | None = None
    warning: str | None = None
    entry_id: int | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class RunSummary:
    report: ScanReport
    outcomes: list[TransferOutcome] = field(default_factory=list)
    dry_run: bool = False

    @property
    def succeeded(self) -> list[TransferOutcome]:
        return [o for o in self.outcomes if o.ok]

    @property
    def failed(self) -> list[TransferOutcome]:
        return [o for o in self.outcomes if not o.ok]

    @property
    def transferred_bytes(self) -> int:
        return sum(o.candidate.size for o in self.succeeded)


@dataclass
class RestoreOutcome:
    entry_id: int
    ok: bool
    message: str
    destination: Path | None = None


class Engine:
    def __init__(
        self,
        config: Config,
        platform: Platform,
        ledger: Ledger,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.platform = platform
        self.ledger = ledger
        self._clock = clock

    @property
    def review_dir(self) -> Path:
        return self.config.review_dir or (self.platform.desktop_dir() / "Review")

    # -- scanning ----------------------------------------------------------
    def sources(self) -> list[Source]:
        cfg, plat = self.config, self.platform
        raw: list[Source] = [
            Source(plat.downloads_dir(), Category.INTERNET_DOWNLOADS, collect_top_level_dirs=True),
            Source(plat.documents_dir(), Category.DOCUMENTS),
        ]
        if cfg.include_desktop:
            raw.append(Source(plat.desktop_dir(), Category.DOCUMENTS))
        if cfg.include_media_folders:
            raw.extend(Source(d, Category.DOCUMENTS) for d in plat.media_dirs())
        raw.extend(Source(d, Category.DOCUMENTS) for d in cfg.extra_folders)
        if cfg.scan_external_drives:
            for vol in plat.external_volumes(include_fixed_drives=cfg.include_fixed_drives):
                raw.append(
                    Source(
                        vol.path,
                        Category.EXTERNAL,
                        external=True,
                        label=vol.label,
                        collect_top_level_dirs=True,
                    )
                )

        seen: set[str] = set()
        unique: list[Source] = []
        for src in raw:
            key = path_key(src.path)
            if key not in seen:
                seen.add(key)
                unique.append(src)
        return unique

    def _rules(self) -> Rules:
        return Rules(
            platform=self.platform,
            review_dir=self.review_dir,
            exclude=self.config.exclude,
            ignored=self.ledger.restored_paths(),
            settle_seconds=self.config.settle_seconds,
            clock=self._clock,
        )

    def scan(self) -> ScanReport:
        scanner = Scanner(
            rules=self._rules(), platform=self.platform, limit_bytes=self.config.size_limit_bytes
        )
        report = scanner.scan(self.sources())
        log.info(
            "Scanned %d files in %d locations: %d candidate(s), %d error(s)",
            report.files_seen,
            len(report.sources),
            len(report.candidates),
            len(report.errors),
        )
        return report

    # -- collecting --------------------------------------------------------
    def action_for(self, candidate: Candidate) -> Action:
        if candidate.source.external:
            return self.config.external_drive_action
        return Action.MOVE

    def run(self, *, dry_run: bool = False) -> RunSummary:
        report = self.scan()
        summary = RunSummary(report=report, dry_run=dry_run)
        if not report.candidates:
            return summary
        if not dry_run:
            self._prepare_review_dir()
        for candidate in report.candidates:
            action = self.action_for(candidate)
            if dry_run:
                dest = self.review_dir / candidate.review_subdir / candidate.path.name
                summary.outcomes.append(TransferOutcome(candidate, action, dest))
            else:
                summary.outcomes.append(self._transfer(candidate, action))
        return summary

    def _prepare_review_dir(self) -> None:
        self.review_dir.mkdir(parents=True, exist_ok=True)
        readme = self.review_dir / "READ ME.txt"
        if not readme.exists():
            readme.write_text(REVIEW_README, encoding="utf-8")

    def _transfer(self, candidate: Candidate, action: Action) -> TransferOutcome:
        src = candidate.path
        try:
            if not candidate.is_dir and src.stat().st_size != candidate.size:
                return TransferOutcome(
                    candidate, action, None, error="changed during scan; will retry next run"
                )
        except FileNotFoundError:
            return TransferOutcome(candidate, action, None, error="no longer exists")
        except OSError as exc:
            return TransferOutcome(candidate, action, None, error=str(exc))

        dest_dir = self.review_dir / candidate.review_subdir
        warning: str | None = None
        recorded_action = action
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            target = fsops.unique_target(dest_dir, src.name)
            reserve = self.config.min_free_space_bytes
            if action is Action.COPY:
                fsops.copy_verified(src, target, candidate.is_dir, reserve)
            else:
                fsops.move_path(src, target, candidate.is_dir, reserve)
        except fsops.PartialMoveError as exc:
            warning = str(exc)
            recorded_action = Action.COPY
        except (OSError, fsops.TransferError) as exc:
            log.warning("Could not %s %s: %s", action.value, src, exc)
            return TransferOutcome(candidate, action, None, error=str(exc))

        entry_id = self.ledger.record(
            action=recorded_action,
            category=str(candidate.review_subdir),
            is_dir=candidate.is_dir,
            size=candidate.size,
            original=src,
            review=target,
        )
        log.info("%s %s -> %s (entry %d)", recorded_action.value, src, target, entry_id)
        return TransferOutcome(
            candidate, recorded_action, target, warning=warning, entry_id=entry_id
        )

    # -- restoring ---------------------------------------------------------
    def restore(self, entry_ids: Sequence[int] | None = None) -> list[RestoreOutcome]:
        """Put items back. ``None`` restores everything still in Review."""
        if entry_ids is None:
            return [self._restore_entry(e) for e in self.ledger.entries(EntryStatus.IN_REVIEW)]
        outcomes = []
        for entry_id in entry_ids:
            entry = self.ledger.get(entry_id)
            if entry is None:
                outcomes.append(RestoreOutcome(entry_id, False, "no such entry"))
            else:
                outcomes.append(self._restore_entry(entry))
        return outcomes

    def _restore_entry(self, entry: LedgerEntry) -> RestoreOutcome:
        if entry.status is not EntryStatus.IN_REVIEW:
            return RestoreOutcome(
                entry.id, False, f"already {entry.status.value.replace('_', ' ')}"
            )
        if not entry.review_path.exists():
            self.ledger.set_status(entry.id, EntryStatus.MISSING)
            return RestoreOutcome(entry.id, False, "no longer in the Review folder")

        original = entry.original_path
        try:
            if entry.action is Action.COPY and original.exists():
                # The original never left; the Review copy is redundant.
                fsops.remove_path(entry.review_path, entry.is_dir)
                self.ledger.set_status(entry.id, EntryStatus.RESTORED)
                return RestoreOutcome(
                    entry.id, True, "original still in place; removed the copy", original
                )

            if not original.parent.is_dir():
                # Never recreate folders on a drive that isn't plugged in.
                return RestoreOutcome(
                    entry.id,
                    False,
                    f"{original.parent} is not available (is the drive connected?)",
                )
            target = (
                original
                if not original.exists()
                else fsops.unique_target(original.parent, original.name)
            )
            fsops.move_path(entry.review_path, target, entry.is_dir)
        except (OSError, fsops.TransferError) as exc:
            return RestoreOutcome(entry.id, False, str(exc))

        self.ledger.set_status(entry.id, EntryStatus.RESTORED)
        log.info("Restored entry %d to %s", entry.id, target)
        return RestoreOutcome(entry.id, True, "restored", target)
