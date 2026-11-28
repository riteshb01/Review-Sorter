"""Human-readable and JSON rendering for CLI results."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from review_sorter.engine import RestoreOutcome, RunSummary
from review_sorter.ledger import LedgerEntry
from review_sorter.models import Action
from review_sorter.scanner import ScanReport
from review_sorter.utils import human_size, shorten_home


class Console:
    """Writes to stdout unless quiet. Safe when stdout is None (pythonw)."""

    def __init__(self, stream: TextIO | None, quiet: bool = False) -> None:
        self._stream = stream
        self.quiet = quiet

    def line(self, text: str = "") -> None:
        if not self.quiet and self._stream is not None:
            print(text, file=self._stream)

    def json(self, data: Any) -> None:
        if self._stream is not None:
            print(json.dumps(data, indent=2, default=str), file=self._stream)


def _item_label(path: Path, is_dir: bool) -> str:
    text = shorten_home(path)
    return text + ("/" if is_dir else "")


def render_scan(console: Console, report: ScanReport, review_dir: Path, limit_mb: float) -> None:
    console.line(f"Review folder : {shorten_home(review_dir)}")
    console.line(f"Size limit    : {limit_mb:g} MB")
    console.line(
        f"Scanned       : {report.files_seen:,} files in {len(report.sources)} location(s)"
    )
    for source in report.sources:
        tag = " (external)" if source.external else ""
        console.line(f"                {shorten_home(source.path)}{tag}")
    console.line()

    if not report.candidates:
        console.line("Nothing over the size limit.")
    else:
        console.line(f"  {'SIZE':>9}  {'GOES TO':<28}  ITEM")
        for c in report.candidates:
            console.line(
                f"  {human_size(c.size):>9}  {c.review_subdir!s:<28}  "
                f"{_item_label(c.path, c.is_dir)}"
            )
        console.line()
        console.line(
            f"{len(report.candidates)} item(s), {human_size(report.total_bytes)} total. "
            "Run `review-sorter run` to collect them."
        )
    _render_notes(console, report)


def _render_notes(console: Console, report: ScanReport) -> None:
    if report.skipped:
        parts = ", ".join(f"{n} {reason}" for reason, n in sorted(report.skipped.items()))
        console.line(f"Skipped large items: {parts}")
    if report.errors:
        console.line(
            f"{len(report.errors)} location(s) could not be read "
            "(run `review-sorter doctor` for details)."
        )


def scan_to_json(report: ScanReport) -> dict[str, Any]:
    return {
        "files_seen": report.files_seen,
        "total_bytes": report.total_bytes,
        "sources": [str(s.path) for s in report.sources],
        "candidates": [
            {
                "path": str(c.path),
                "size": c.size,
                "is_dir": c.is_dir,
                "destination": str(c.review_subdir),
                "external": c.source.external,
                "internet_origin": c.internet_origin,
            }
            for c in report.candidates
        ],
        "skipped": dict(report.skipped),
        "errors": [{"path": str(p), "error": e} for p, e in report.errors],
    }


def render_run(console: Console, summary: RunSummary) -> None:
    if summary.dry_run:
        console.line("Dry run: nothing will be moved.\n")
    if not summary.outcomes:
        console.line("Nothing over the size limit. All clear.")
        _render_notes(console, summary.report)
        return

    verbs = {Action.MOVE: "moved", Action.COPY: "copied"}
    for o in summary.outcomes:
        label = _item_label(o.candidate.path, o.candidate.is_dir)
        size = human_size(o.candidate.size)
        if not o.ok:
            console.line(f"  FAILED  {size:>9}  {label}\n          {o.error}")
            continue
        verb = "would " + o.action.value if summary.dry_run else verbs[o.action]
        console.line(f"  {verb:<12} {size:>9}  {label}")
        if o.destination:
            console.line(f"  {'':<12} {'':>9}  -> {shorten_home(o.destination)}")
        if o.warning:
            console.line(f"  WARNING  {o.warning}")

    console.line()
    if summary.dry_run:
        console.line(f"{len(summary.outcomes)} item(s) would be collected.")
    else:
        console.line(
            f"Collected {len(summary.succeeded)} item(s), "
            f"{human_size(summary.transferred_bytes)}. "
            f"{len(summary.failed)} failed."
        )
    _render_notes(console, summary.report)


def render_history(console: Console, entries: Sequence[LedgerEntry]) -> None:
    if not entries:
        console.line("Nothing in the Review folder history.")
        return
    console.line(f"  {'ID':>4}  {'DATE':<10}  {'ACTION':<6}  {'SIZE':>9}  {'STATUS':<9}  ORIGINAL")
    for e in entries:
        console.line(
            f"  {e.id:>4}  {e.created_at.astimezone():%Y-%m-%d}  {e.action.value:<6}  "
            f"{human_size(e.size):>9}  {e.status.value.replace('_', ' '):<9}  "
            f"{_item_label(e.original_path, e.is_dir)}"
        )


def history_to_json(entries: Sequence[LedgerEntry]) -> list[dict[str, Any]]:
    return [
        {
            "id": e.id,
            "created_at": e.created_at.isoformat(),
            "action": e.action.value,
            "status": e.status.value,
            "size": e.size,
            "is_dir": e.is_dir,
            "original_path": str(e.original_path),
            "review_path": str(e.review_path),
        }
        for e in entries
    ]


def render_restore(console: Console, outcomes: Sequence[RestoreOutcome]) -> None:
    if not outcomes:
        console.line("Nothing to restore.")
        return
    for o in outcomes:
        status = "ok    " if o.ok else "FAILED"
        where = f" -> {shorten_home(o.destination)}" if o.destination else ""
        console.line(f"  [{status}] #{o.entry_id}: {o.message}{where}")
