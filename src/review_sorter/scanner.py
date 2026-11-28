"""Walks source folders and returns items that exceed the size limit."""

from __future__ import annotations

import logging
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from review_sorter.fsops import dir_stats
from review_sorter.models import Candidate, Source
from review_sorter.platforms.base import Platform
from review_sorter.rules import Rules
from review_sorter.utils import path_key

log = logging.getLogger(__name__)


@dataclass
class ScanReport:
    candidates: list[Candidate] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    files_seen: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    errors: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(c.size for c in self.candidates)


class Scanner:
    def __init__(self, *, rules: Rules, platform: Platform, limit_bytes: int) -> None:
        self._rules = rules
        self._platform = platform
        self._limit = limit_bytes

    def scan(self, sources: Sequence[Source]) -> ScanReport:
        report = ScanReport()
        root_keys = {path_key(s.path) for s in sources}
        for source in sources:
            if not source.path.is_dir():
                log.debug("Skipping missing source %s", source.path)
                continue
            report.sources.append(source)
            # Other sources nested inside this one are scanned on their own,
            # so they keep their own category.
            nested = root_keys - {path_key(source.path)}
            self._scan_source(source, report, nested)
        report.candidates.sort(key=lambda c: c.size, reverse=True)
        return report

    def _scan_source(self, source: Source, report: ScanReport, nested: set[str]) -> None:
        claimed: set[str] = set()
        if source.collect_top_level_dirs:
            self._collect_top_level_dirs(source, report, claimed, nested)

        stack = [source.path]
        while stack:
            current = stack.pop()
            try:
                entries = os.scandir(current)
            except OSError as exc:
                report.errors.append((current, exc.strerror or str(exc)))
                continue
            with entries:
                for entry in entries:
                    path = Path(entry.path)
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            key = path_key(path)
                            if key in claimed or key in nested:
                                continue
                            if self._rules.skip_dir(path) or self._rules.is_project(path):
                                continue
                            stack.append(path)
                        elif entry.is_file(follow_symlinks=False):
                            report.files_seen += 1
                            st = entry.stat(follow_symlinks=False)
                            if st.st_size <= self._limit:
                                continue
                            reason = self._rules.skip_file(path, st)
                            if reason:
                                report.skipped[reason] += 1
                                log.debug("Skip %s (%s)", path, reason)
                                continue
                            report.candidates.append(
                                Candidate(
                                    path=path,
                                    size=st.st_size,
                                    source=source,
                                    internet_origin=self._platform.is_internet_download(path),
                                )
                            )
                    except OSError as exc:
                        report.errors.append((path, exc.strerror or str(exc)))

    def _collect_top_level_dirs(
        self, source: Source, report: ScanReport, claimed: set[str], nested: set[str]
    ) -> None:
        try:
            with os.scandir(source.path) as entries:
                dirs = [
                    Path(e.path)
                    for e in entries
                    if not e.is_symlink() and e.is_dir(follow_symlinks=False)
                ]
        except OSError as exc:
            report.errors.append((source.path, exc.strerror or str(exc)))
            return

        for path in dirs:
            key = path_key(path)
            if key in nested or self._rules.skip_dir(path) or self._rules.is_project(path):
                continue
            size, newest = dir_stats(path)
            if size <= self._limit:
                continue
            if self._rules.recently_modified(newest):
                report.skipped["recently modified"] += 1
                continue
            claimed.add(key)
            report.candidates.append(Candidate(path=path, size=size, source=source, is_dir=True))
