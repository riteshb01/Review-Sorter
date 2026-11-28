from __future__ import annotations

from pathlib import Path

from conftest import FakePlatform, make_file
from review_sorter.config import Config
from review_sorter.engine import Engine
from review_sorter.ledger import EntryStatus, Ledger
from review_sorter.models import Action
from review_sorter.platforms.base import Volume


def engine(config: Config, platform: FakePlatform, ledger: Ledger) -> Engine:
    return Engine(config, platform, ledger)


def test_dry_run_changes_nothing(config: Config, platform: FakePlatform, ledger: Ledger) -> None:
    f = make_file(platform.downloads_dir() / "movie.mp4", 5000)
    summary = engine(config, platform, ledger).run(dry_run=True)
    assert len(summary.outcomes) == 1
    assert f.exists()
    assert not (platform.desktop_dir() / "Review").exists()
    assert ledger.entries() == []


def test_run_moves_and_records(config: Config, platform: FakePlatform, ledger: Ledger) -> None:
    dl = make_file(platform.downloads_dir() / "movie.mp4", 5000)
    doc = make_file(platform.documents_dir() / "backup.iso", 6000)
    summary = engine(config, platform, ledger).run()

    review = platform.desktop_dir() / "Review"
    assert not dl.exists() and not doc.exists()
    assert (review / "Internet Downloads" / "movie.mp4").exists()
    assert (review / "Documents" / "backup.iso").exists()
    assert (review / "READ ME.txt").exists()
    assert summary.transferred_bytes == 11000 and not summary.failed
    assert {e.original_path for e in ledger.entries(EntryStatus.IN_REVIEW)} == {dl, doc}


def test_name_collisions_never_overwrite(
    config: Config, platform: FakePlatform, ledger: Ledger
) -> None:
    make_file(platform.downloads_dir() / "a.iso", 5000)
    make_file(platform.documents_dir() / "a.iso", 5000)
    existing = make_file(platform.desktop_dir() / "Review" / "Documents" / "a.iso", 10)
    engine(config, platform, ledger).run()
    assert existing.stat().st_size == 10
    assert (platform.desktop_dir() / "Review" / "Documents" / "a (1).iso").exists()


def test_external_drive_is_copied_by_default(
    config: Config, platform: FakePlatform, ledger: Ledger, tmp_path: Path
) -> None:
    drive = tmp_path / "USB"
    f = make_file(drive / "clip.mov", 5000)
    platform.volumes = [Volume(drive, "USB")]
    summary = engine(config, platform, ledger).run()
    assert f.exists()
    assert (platform.desktop_dir() / "Review" / "External Drives" / "USB" / "clip.mov").exists()
    assert summary.outcomes[0].action is Action.COPY


def test_external_drive_move_option(
    config: Config, platform: FakePlatform, ledger: Ledger, tmp_path: Path
) -> None:
    config.external_drive_action = Action.MOVE
    f = make_file(tmp_path / "USB" / "clip.mov", 5000)
    platform.volumes = [Volume(tmp_path / "USB", "USB")]
    engine(config, platform, ledger).run()
    assert not f.exists()


def test_restore_puts_items_back_and_remembers(
    config: Config, platform: FakePlatform, ledger: Ledger
) -> None:
    f = make_file(platform.downloads_dir() / "movie.mp4", 5000)
    eng = engine(config, platform, ledger)
    eng.run()
    outcomes = eng.restore()
    assert [o.ok for o in outcomes] == [True]
    assert f.exists()
    assert ledger.entries(EntryStatus.RESTORED)[0].original_path == f

    # A restored item is the user's choice to keep it: never collected again.
    assert eng.run().outcomes == []
    assert f.exists()


def test_restore_copy_removes_redundant_review_copy(
    config: Config, platform: FakePlatform, ledger: Ledger, tmp_path: Path
) -> None:
    f = make_file(tmp_path / "USB" / "clip.mov", 5000)
    platform.volumes = [Volume(tmp_path / "USB", "USB")]
    eng = engine(config, platform, ledger)
    review_copy = eng.run().outcomes[0].destination
    assert review_copy is not None and review_copy.exists()
    assert eng.restore()[0].ok
    assert f.exists() and not review_copy.exists()


def test_restore_refuses_when_drive_unplugged(
    config: Config, platform: FakePlatform, ledger: Ledger, tmp_path: Path
) -> None:
    config.external_drive_action = Action.MOVE
    drive = tmp_path / "USB"
    make_file(drive / "sub" / "clip.mov", 5000)
    platform.volumes = [Volume(drive, "USB")]
    eng = engine(config, platform, ledger)
    eng.run()
    import shutil

    shutil.rmtree(drive)  # "unplug"
    outcome = eng.restore()[0]
    assert not outcome.ok and "connected" in outcome.message
    assert not drive.exists()  # never recreated on the wrong disk


def test_restore_missing_and_unknown(
    config: Config, platform: FakePlatform, ledger: Ledger
) -> None:
    make_file(platform.downloads_dir() / "movie.mp4", 5000)
    eng = engine(config, platform, ledger)
    dest = eng.run().outcomes[0].destination
    assert dest is not None
    dest.unlink()  # user deleted it from Review
    assert not eng.restore()[0].ok
    assert ledger.entries()[0].status is EntryStatus.MISSING
    assert eng.restore([999])[0].message == "no such entry"


def test_file_changed_since_scan_is_skipped(
    config: Config, platform: FakePlatform, ledger: Ledger
) -> None:
    f = make_file(platform.downloads_dir() / "movie.mp4", 5000)
    eng = engine(config, platform, ledger)
    report = eng.scan()
    with f.open("ab") as fh:
        fh.write(b"more")
    outcome = eng._transfer(report.candidates[0], Action.MOVE)
    assert not outcome.ok and f.exists()
