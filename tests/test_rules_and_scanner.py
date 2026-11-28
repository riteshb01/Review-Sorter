from __future__ import annotations

import time
from pathlib import Path

from conftest import FakePlatform, make_file
from review_sorter.models import Category, Source
from review_sorter.rules import Rules
from review_sorter.scanner import Scanner

LIMIT = 1024


def scanner_for(platform: FakePlatform, **rule_kwargs: object) -> Scanner:
    rules = Rules(
        platform=platform,
        review_dir=platform.desktop_dir() / "Review",
        settle_seconds=60,
        **rule_kwargs,
    )  # type: ignore[arg-type]
    return Scanner(rules=rules, platform=platform, limit_bytes=LIMIT)


def downloads(platform: FakePlatform) -> Source:
    return Source(
        platform.downloads_dir(), Category.INTERNET_DOWNLOADS, collect_top_level_dirs=True
    )


def documents(platform: FakePlatform) -> Source:
    return Source(platform.documents_dir(), Category.DOCUMENTS)


def paths(report) -> set[Path]:  # type: ignore[no-untyped-def]
    return {c.path for c in report.candidates}


def test_finds_only_files_over_limit(platform: FakePlatform) -> None:
    big = make_file(platform.downloads_dir() / "movie.mp4", 5000)
    make_file(platform.downloads_dir() / "small.pdf", 500)
    report = scanner_for(platform).scan([downloads(platform)])
    assert paths(report) == {big}
    assert report.files_seen == 2


def test_skips_in_progress_hidden_and_recent(platform: FakePlatform) -> None:
    d = platform.downloads_dir()
    make_file(d / "game.crdownload", 5000)
    make_file(d / ".hidden.iso", 5000)
    make_file(d / "fresh.iso", 5000, mtime=time.time())
    report = scanner_for(platform).scan([downloads(platform)])
    assert report.candidates == []
    assert report.skipped["download in progress"] == 1
    assert report.skipped["recently modified"] == 1


def test_skips_cloud_placeholders(platform: FakePlatform) -> None:
    f = make_file(platform.documents_dir() / "onedrive.mov", 5000)
    platform.placeholders.add(f)
    report = scanner_for(platform).scan([documents(platform)])
    assert report.candidates == []
    assert report.skipped["cloud-only file"] == 1


def test_never_descends_into_projects_bundles_or_system_dirs(platform: FakePlatform) -> None:
    docs = platform.documents_dir()
    (docs / "proj" / ".git").mkdir(parents=True)
    make_file(docs / "proj" / "data.csv", 5000)
    make_file(docs / "Thing.app" / "Contents" / "bin", 5000)
    make_file(docs / "node_modules" / "x.bin", 5000)
    keep = make_file(docs / "backup.iso", 5000)
    report = scanner_for(platform).scan([documents(platform)])
    assert paths(report) == {keep}


def test_top_level_download_folder_collected_as_one_item(platform: FakePlatform) -> None:
    folder = platform.downloads_dir() / "extracted"
    make_file(folder / "a.bin", 700)
    make_file(folder / "b.bin", 700)
    report = scanner_for(platform).scan([downloads(platform)])
    assert len(report.candidates) == 1
    item = report.candidates[0]
    assert item.path == folder and item.is_dir and item.size == 1400


def test_review_dir_and_exclusions_are_ignored(platform: FakePlatform) -> None:
    desktop = Source(platform.desktop_dir(), Category.DOCUMENTS)
    make_file(platform.desktop_dir() / "Review" / "Documents" / "old.iso", 5000)
    make_file(platform.desktop_dir() / "Keep" / "vm.img", 5000)
    scanner = scanner_for(platform, exclude=[platform.desktop_dir() / "Keep"])
    assert scanner.scan([desktop]).candidates == []


def test_nested_sources_keep_their_own_category(platform: FakePlatform) -> None:
    home_src = Source(platform.home, Category.DOCUMENTS)
    f = make_file(platform.downloads_dir() / "setup.dmg", 5000)
    report = scanner_for(platform).scan([home_src, downloads(platform)])
    assert [c.source.category for c in report.candidates] == [Category.INTERNET_DOWNLOADS]
    assert paths(report) == {f}


def test_internet_origin_routes_to_internet_downloads(platform: FakePlatform) -> None:
    f = make_file(platform.documents_dir() / "dataset.zip", 5000)
    platform.internet.add(f)
    report = scanner_for(platform).scan([documents(platform)])
    assert report.candidates[0].review_subdir == Path("Internet Downloads")


def test_external_items_go_under_drive_label(platform: FakePlatform, tmp_path: Path) -> None:
    drive = tmp_path / "USB"
    f = make_file(drive / "footage.mov", 5000)
    src = Source(drive, Category.EXTERNAL, external=True, label="My: USB")
    report = scanner_for(platform).scan([src])
    assert paths(report) == {f}
    assert report.candidates[0].review_subdir == Path("External Drives") / "My_ USB"


def test_unreadable_folder_is_reported_not_fatal(platform: FakePlatform) -> None:
    missing = Source(platform.home / "nope", Category.DOCUMENTS)
    report = scanner_for(platform).scan([missing, documents(platform)])
    assert report.errors == []
    assert len(report.sources) == 1
