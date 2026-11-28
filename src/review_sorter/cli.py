"""Command-line interface: `review-sorter <command>`."""

from __future__ import annotations

import argparse
import logging
import os
import platform as py_platform
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

from review_sorter import __version__
from review_sorter.config import Config, ConfigError, load_config, write_default_config
from review_sorter.engine import Engine
from review_sorter.ledger import EntryStatus, Ledger
from review_sorter.lock import AlreadyRunningError, InstanceLock
from review_sorter.logging_setup import configure_logging
from review_sorter.output import (
    Console,
    history_to_json,
    render_history,
    render_restore,
    render_run,
    render_scan,
    scan_to_json,
)
from review_sorter.platforms import Platform, SchedulerError, get_platform, is_supported
from review_sorter.utils import human_size, shorten_home


class ExitCode(IntEnum):
    OK = 0
    PARTIAL_FAILURE = 1
    USAGE_ERROR = 2
    ALREADY_RUNNING = 3
    INTERRUPTED = 130


@dataclass
class AppContext:
    config: Config
    config_path: Path
    platform: Platform
    console: Console
    log: logging.Logger

    @property
    def ledger_path(self) -> Path:
        return self.platform.data_dir() / "ledger.sqlite3"

    @property
    def lock_path(self) -> Path:
        return self.platform.data_dir() / "review-sorter.lock"

    @contextmanager
    def engine(self) -> Iterator[Engine]:
        with Ledger(self.ledger_path) as ledger:
            yield Engine(self.config, self.platform, ledger)


# -- commands ----------------------------------------------------------------


def cmd_scan(ctx: AppContext, args: argparse.Namespace) -> int:
    with ctx.engine() as engine:
        report = engine.scan()
        if args.json:
            ctx.console.json(scan_to_json(report))
        else:
            render_scan(ctx.console, report, engine.review_dir, ctx.config.size_limit_mb)
    return ExitCode.OK


def _run_once(ctx: AppContext, *, dry_run: bool, notify: bool) -> int:
    with ctx.engine() as engine:
        summary = engine.run(dry_run=dry_run)
        render_run(ctx.console, summary)
        if notify and not dry_run and summary.succeeded:
            ctx.platform.notify(
                "Large files ready to review",
                f"{len(summary.succeeded)} item(s), {human_size(summary.transferred_bytes)} "
                f"moved to {engine.review_dir.name} on your Desktop.",
            )
    return ExitCode.PARTIAL_FAILURE if summary.failed else ExitCode.OK


def cmd_run(ctx: AppContext, args: argparse.Namespace) -> int:
    notify = ctx.config.notifications if args.notify is None else args.notify
    if args.dry_run:
        return _run_once(ctx, dry_run=True, notify=False)
    with InstanceLock(ctx.lock_path):
        return _run_once(ctx, dry_run=False, notify=notify)


def cmd_watch(ctx: AppContext, args: argparse.Namespace) -> int:
    interval = args.interval or ctx.config.watch_interval_minutes
    notify = ctx.config.notifications
    with InstanceLock(ctx.lock_path):
        ctx.console.line(f"Watching every {interval} min. Press Ctrl+C to stop.")
        while True:
            try:
                _run_once(ctx, dry_run=False, notify=notify)
            except Exception:  # keep the watcher alive; details go to the log
                ctx.log.exception("Run failed")
            next_run = time.localtime(time.time() + interval * 60)
            ctx.console.line(f"\nNext scan at {time.strftime('%H:%M', next_run)}.")
            time.sleep(interval * 60)


def cmd_restore(ctx: AppContext, args: argparse.Namespace) -> int:
    if not args.all and not args.ids:
        ctx.console.line("Give one or more IDs from `review-sorter history`, or --all.")
        return ExitCode.USAGE_ERROR
    with InstanceLock(ctx.lock_path), ctx.engine() as engine:
        outcomes = engine.restore(None if args.all else args.ids)
    render_restore(ctx.console, outcomes)
    return ExitCode.OK if all(o.ok for o in outcomes) else ExitCode.PARTIAL_FAILURE


def cmd_history(ctx: AppContext, args: argparse.Namespace) -> int:
    with Ledger(ctx.ledger_path) as ledger:
        entries = ledger.entries(None if args.all else EntryStatus.IN_REVIEW)
    if args.json:
        ctx.console.json(history_to_json(entries))
    else:
        render_history(ctx.console, entries)
    return ExitCode.OK


def cmd_config(ctx: AppContext, args: argparse.Namespace) -> int:
    if args.config_action == "path":
        ctx.console.line(str(ctx.config_path))
    elif args.config_action == "init":
        if write_default_config(ctx.config_path, overwrite=args.force):
            ctx.console.line(f"Wrote {ctx.config_path}")
        else:
            ctx.console.line(f"{ctx.config_path} already exists (use --force to overwrite).")
    else:
        source = ctx.config_path if ctx.config_path.exists() else "built-in defaults"
        ctx.console.line(f"# Effective settings (from {source})")
        for key, value in ctx.config.to_dict().items():
            ctx.console.line(f"{key} = {value!r}")
    return ExitCode.OK


def cmd_schedule(ctx: AppContext, args: argparse.Namespace) -> int:
    try:
        if args.schedule_action == "install":
            interval = args.interval or ctx.config.watch_interval_minutes
            command = ctx.platform.scheduled_command()
            if ctx.config_path != default_config_path(ctx.platform):
                # Global options must come before the subcommand.
                at = command.index("run")
                command[at:at] = ["--config", str(ctx.config_path.resolve())]
            ctx.console.line(ctx.platform.install_schedule(interval, command))
        elif args.schedule_action == "remove":
            ctx.console.line(ctx.platform.uninstall_schedule())
        else:
            state = "installed" if ctx.platform.schedule_installed() else "not installed"
            ctx.console.line(f"Background schedule: {state}")
    except SchedulerError as exc:
        ctx.console.line(f"Error: {exc}")
        return ExitCode.PARTIAL_FAILURE
    return ExitCode.OK


def cmd_doctor(ctx: AppContext, args: argparse.Namespace) -> int:
    out = ctx.console.line
    plat = ctx.platform
    out(f"Review Sorter {__version__}")
    out(f"Python        {py_platform.python_version()} ({sys.executable})")
    out(f"OS            {plat.name} / {py_platform.platform()}")
    if not is_supported():
        out("              note: macOS and Windows are the supported platforms")
    out(
        f"Config        {shorten_home(ctx.config_path)}"
        f"{'' if ctx.config_path.exists() else ' (not created, using defaults)'}"
    )
    out(f"Ledger        {shorten_home(ctx.ledger_path)}")
    out(f"Logs          {shorten_home(plat.log_dir())}")
    out(f"Schedule      {'installed' if plat.schedule_installed() else 'not installed'}")

    problems = 0
    with ctx.engine() as engine:
        out(f"Review folder {shorten_home(engine.review_dir)}")
        out("\nLocations:")
        for source in engine.sources():
            status = _check_readable(source.path)
            problems += status not in ("ok", "missing")
            kind = "external" if source.external else source.category.value
            out(f"  [{status:^9}] {shorten_home(source.path)}  ({kind})")
    if problems and sys.platform == "darwin":
        out(
            "\nmacOS is blocking access to some folders. Grant your terminal (and, for the\n"
            "schedule, the Python binary above) access in System Settings >\n"
            "Privacy & Security > Files and Folders or Full Disk Access."
        )
    return ExitCode.PARTIAL_FAILURE if problems else ExitCode.OK


def _check_readable(path: Path) -> str:
    if not path.exists():
        return "missing"
    try:
        with os.scandir(path) as it:
            next(it, None)
        return "ok"
    except PermissionError:
        return "denied"
    except OSError:
        return "error"


# -- parser ------------------------------------------------------------------


def default_config_path(plat: Platform) -> Path:
    return plat.config_dir() / "config.toml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="review-sorter",
        description="Gather large downloads, documents and external-drive files into "
        "a Review folder on your Desktop.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", type=Path, help="path to a config.toml")
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument(
        "-v", "--verbose", action="count", default=0, help="more output (-vv for debug)"
    )
    verbosity.add_argument("-q", "--quiet", action="store_true", help="only print errors")

    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True

    p = sub.add_parser("scan", help="show what would be collected (changes nothing)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("run", help="collect large items into the Review folder")
    p.add_argument("--dry-run", action="store_true", help="show actions without doing them")
    notify = p.add_mutually_exclusive_group()
    notify.add_argument("--notify", dest="notify", action="store_true", default=None)
    notify.add_argument("--no-notify", dest="notify", action="store_false")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("watch", help="keep running and collect periodically")
    p.add_argument("--interval", type=_interval, help="minutes between scans")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("restore", help="put items back where they came from")
    p.add_argument("ids", nargs="*", type=int, help="entry IDs from `history`")
    p.add_argument("--all", action="store_true", help="restore everything still in Review")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("history", help="list items placed in Review")
    p.add_argument("--all", action="store_true", help="include restored and missing items")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("config", help="show or create the config file")
    p.add_argument("config_action", choices=("show", "init", "path"), nargs="?", default="show")
    p.add_argument("--force", action="store_true", help="overwrite on init")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("schedule", help="run automatically in the background")
    p.add_argument("schedule_action", choices=("install", "remove", "status"))
    p.add_argument("--interval", type=_interval, help="minutes between runs")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("doctor", help="check folders, permissions and setup")
    p.set_defaults(func=cmd_doctor)
    return parser


def _interval(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 1439:
        raise argparse.ArgumentTypeError("interval must be between 1 and 1439 minutes")
    return value


def main(
    argv: Sequence[str] | None = None,
    *,
    platform_factory: Callable[[], Platform] = get_platform,
) -> int:
    args = build_parser().parse_args(argv)
    plat = platform_factory()
    verbosity = -1 if args.quiet else args.verbose
    log = configure_logging(plat.log_dir(), verbosity)
    console = Console(sys.stdout, quiet=args.quiet)

    config_path = args.config or default_config_path(plat)
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return ExitCode.USAGE_ERROR

    ctx = AppContext(config, config_path, plat, console, log)
    try:
        return int(args.func(ctx, args))
    except AlreadyRunningError as exc:
        if not args.quiet:
            print(exc, file=sys.stderr)
        return ExitCode.ALREADY_RUNNING
    except KeyboardInterrupt:
        console.line("\nStopped.")
        return ExitCode.INTERRUPTED
    except Exception as exc:
        log.exception("Unexpected error")
        print(f"Error: {exc}. Details are in {plat.log_dir()}", file=sys.stderr)
        return ExitCode.PARTIAL_FAILURE


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
