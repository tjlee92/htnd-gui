"""Quick sync against a small server on this PC. Nothing here reaches the internet or a real node's data."""

import os
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from htnd_gui import node, nodeargs, quicksync, settings  # noqa: E402
from htnd_gui.quicksync import Cancelled, QuickSyncError  # noqa: E402
from fake_quicksync import PREFIX, Server, good_archive, make_archive  # noqa: E402

@pytest.fixture
def database(tmp_path):
    """Old node data, with a neighbor that must never be touched."""
    folder = quicksync.database_dir(tmp_path / "data", "hoosat-mainnet")
    folder.mkdir(parents=True)
    (folder / "CURRENT").write_bytes(b"old")
    (folder.parent / "peers.json").write_bytes(b"mine")
    return folder


def run(server: Server, database: Path, **options) -> list[int]:
    steps: list[int] = []
    quicksync.replace_database(database, server.source, on_step=steps.append, **options)
    return steps


def untouched(database: Path) -> bool:
    return (database / "CURRENT").read_bytes() == b"old"


def leftovers(database: Path) -> list[str]:
    return sorted(p.name for p in database.parent.iterdir() if p.name not in ("datadir2", "peers.json"))


def test_the_copy_replaces_only_the_database(server, database):
    seen = []
    steps = run(server(good_archive()), database, on_progress=lambda done, total: seen.append((done, total)))
    assert steps == [quicksync.CHECKING, quicksync.REMOVING, quicksync.DOWNLOADING, quicksync.VERIFYING, quicksync.STARTING]
    assert (database / "CURRENT").read_bytes() == b"new"
    assert (database / "sub" / "000001.sst").stat().st_size == 300_000
    assert not (database / "peers.json").exists() and not (database.parent / "htnd.conf").exists()
    assert (database.parent / "peers.json").read_bytes() == b"mine"
    assert leftovers(database) == []
    assert seen[-1][0] == seen[-1][1]


def test_it_works_with_no_data_yet(server, tmp_path):
    database = quicksync.database_dir(tmp_path / "new", "hoosat-mainnet")
    run(server(good_archive()), database)
    assert (database / "version").read_bytes() == b"1"


def test_a_wrong_checksum_leaves_no_data_and_says_so(server, database):
    one = server(good_archive())
    one.sha = "0" * 64
    with pytest.raises(QuickSyncError, match="failed verification") as caught:
        run(one, database)
    assert caught.value.data_removed and not database.exists() and leftovers(database) == []


def test_a_cut_off_download_is_an_error(server, database):
    whole = good_archive()
    one = server(whole[: len(whole) // 2])
    with pytest.raises(QuickSyncError) as caught:
        run(one, database)
    assert caught.value.data_removed and leftovers(database) == []


def test_the_copy_changing_during_the_download_starts_over_once(server, database):
    first, second = good_archive(b"first"), good_archive(b"second")
    one = server(first)
    one.payloads = [second, second]  # Described as `first` when checked; `second` is what arrives.
    run(one, database)
    assert (database / "CURRENT").read_bytes() == b"second" and leftovers(database) == []
    assert one.downloads == 2


@pytest.mark.parametrize("why", ["preflight", "space", "server", "description"])
def test_every_failed_check_leaves_the_old_data(server, database, monkeypatch, why):
    one = server(good_archive())
    preflight = lambda: ""
    source = one.source
    if why == "preflight":
        preflight = lambda: "htnd does not match."
    elif why == "space":
        monkeypatch.setattr(quicksync.sysstats, "drive_space", lambda folder: ("T:", 10, 100))
    elif why == "server":
        source = quicksync.Source("http://127.0.0.1:1/metadata.json", "http://127.0.0.1:1/archive.tar.gz")
    else:  # metadata.json gives one size and the file has another.
        monkeypatch.setattr(quicksync, "parse_metadata", lambda body: quicksync.Snapshot(0, 5, "a" * 64))
    with pytest.raises(QuickSyncError) as caught:
        quicksync.replace_database(database, source, preflight)
    assert not caught.value.data_removed and untouched(database)


def test_cancel_during_the_download_leaves_nothing(server, database):
    arrived = []
    with pytest.raises(Cancelled) as caught:
        run(server(good_archive()), database, on_progress=lambda done, total: arrived.append(done), cancelled=lambda: bool(arrived))
    assert caught.value.data_removed and not database.exists() and leftovers(database) == []


def test_cancel_before_anything_is_deleted(server, database):
    with pytest.raises(Cancelled) as caught:
        run(server(good_archive()), database, cancelled=lambda: True)
    assert not caught.value.data_removed and untouched(database)


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows refuses to rename a folder with an open file.")
def test_data_that_a_program_has_open_is_not_deleted(server, database):
    with (database / "CURRENT").open("rb"):
        with pytest.raises(QuickSyncError, match="in use") as caught:
            run(server(good_archive()), database)
    assert not caught.value.data_removed and untouched(database)


@pytest.mark.skipif(sys.platform != "win32", reason="Junctions are a Windows thing.")
def test_data_behind_a_link_is_left_alone(server, database, tmp_path):
    import _winapi

    elsewhere = tmp_path / "elsewhere"
    database.rename(elsewhere)
    _winapi.CreateJunction(str(elsewhere), str(database))
    with pytest.raises(QuickSyncError, match="is a link") as caught:
        run(server(good_archive()), database)
    assert not caught.value.data_removed and untouched(elsewhere) and database.is_junction()


def link(name: str, target: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = tarfile.SYMTYPE, target
    return info


@pytest.mark.parametrize(
    "name",
    [PREFIX + "../../../escaped", "/escaped", PREFIX + "a\\..\\escaped", PREFIX + "C:/escaped", PREFIX + "CON", PREFIX + "trailing."],
)
def test_names_that_could_write_elsewhere_are_refused(server, database, tmp_path, name):
    with pytest.raises(QuickSyncError, match="not allowed"):
        run(server(make_archive({PREFIX + "version": b"1", name: b"x"})), database)
    assert not list(tmp_path.rglob("escaped")) and leftovers(database) == []


def test_links_are_refused(server, database):
    with pytest.raises(QuickSyncError, match="not allowed"):
        run(server(make_archive({PREFIX + "version": b"1"}, [link(PREFIX + "link", "C:/Windows")])), database)


def test_an_archive_for_something_else_is_refused(server, database):
    with pytest.raises(QuickSyncError, match="does not contain"):
        run(server(make_archive({"datadir/hoosat-testnet/datadir2/version": b"1"})), database)


def test_when_quick_sync_is_offered():
    now = 1_000_000.0
    copy = quicksync.Snapshot(now - 600, 1, "")
    assert quicksync.offer_reason(None, copy, now) == "none"
    assert quicksync.offer_reason(quicksync.LocalData(1, now - 3600), copy, now) == ""
    assert quicksync.offer_reason(quicksync.LocalData(1, now - 2 * 86400), copy, now) == "old"
    stale = quicksync.Snapshot(now - 3 * 86400, 1, "")  # Older than what is here.
    assert quicksync.offer_reason(quicksync.LocalData(1, now - 2 * 86400), stale, now) == ""


def test_free_space_needed_is_twice_the_download():
    assert quicksync.space_needed(3_703_831_019) == 2 * 3_703_831_019


def test_local_data_is_the_newest_file(tmp_path):
    assert quicksync.local_data(tmp_path / "nothing") is None
    (tmp_path / "a").mkdir()
    assert quicksync.local_data(tmp_path) is None  # Empty folders are not data.
    (tmp_path / "a" / "old").write_bytes(b"12")
    (tmp_path / "new").write_bytes(b"345")
    os.utime(tmp_path / "a" / "old", (1000, 1000))
    found = quicksync.local_data(tmp_path)
    assert found.size == 5 and abs(found.newest - time.time()) < 60


def test_the_words_for_times():
    now = datetime(2026, 12, 20, 15, 0).timestamp()
    at = lambda *parts: datetime(*parts).timestamp()
    assert quicksync.made_text(at(2026, 12, 20, 13, 39), now) == "today at 1:39 PM"
    assert quicksync.made_text(at(2026, 12, 19, 23, 5), now) == "yesterday at 11:05 PM"
    assert quicksync.made_text(at(2026, 12, 8, 9, 0), now) == "on December 8 at 9:00 AM"
    assert quicksync.made_short(at(2026, 12, 20, 13, 39), now) == "Today 1:39 PM"
    assert quicksync.made_short(at(2026, 12, 8, 9, 0), now) == "Dec 8 9:00 AM"
    assert quicksync.age_text(25 * 3600) == "1 day ago" and quicksync.age_text(3.5 * 86400) == "3 days ago"


def test_the_published_description_is_read():
    snapshot = quicksync.parse_metadata({"created": "2026-12-20T12:26:20Z", "size_bytes": 3703831019, "sha256": "AB" * 32})
    assert snapshot.size == 3703831019 and snapshot.sha256 == "ab" * 32
    assert snapshot.created == datetime.fromisoformat("2026-12-20T12:26:20+00:00").timestamp()
    for bad in ({}, {"created": "soon", "size_bytes": 1, "sha256": "a" * 64}, {"created": "2026-12-20T00:00:00Z", "size_bytes": 0, "sha256": "a" * 64}, []):
        with pytest.raises(QuickSyncError):
            quicksync.parse_metadata(bad)


# ---- the one-time --reset-db ----

def started_with(monkeypatch, extra: str, **options) -> list[str]:
    """The arguments htnd would be started with, without starting anything."""
    seen: list[str] = []

    def fake(command, **_):
        seen.extend(command)
        raise OSError(1, "not really")

    monkeypatch.setattr(node.subprocess, "Popen", fake)
    s = settings.Settings(extra_args=extra)
    manager = node.NodeManager(lambda: s)
    manager._by_user = options.get("by_user", True)
    manager._clean = options.get("clean", False)
    manager._fresh_copy = options.get("fresh_copy", False)
    manager.state = node.STARTING
    manager._spawn()
    return seen


def test_reset_db_is_only_ever_on_the_start_that_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    assert "--reset-db" not in started_with(monkeypatch, "")
    assert started_with(monkeypatch, "", clean=True).count("--reset-db") == 1
    assert started_with(monkeypatch, "--reset-db", clean=True).count("--reset-db") == 1
    assert "--reset-db" in started_with(monkeypatch, "--reset-db")  # The user's own, on the user's own start.
    assert "--reset-db" not in started_with(monkeypatch, "--reset-db", by_user=False)  # An automatic restart.
    assert "--reset-db" not in started_with(monkeypatch, "--reset-db", fresh_copy=True)
    assert nodeargs.without_reset_db(["--reset-db=1", "--x"]) == ["--x"]


def test_a_hold_keeps_the_node_stopped_and_goes_back(monkeypatch, tmp_path):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    s = settings.Settings()
    manager = node.NodeManager(lambda: s)
    assert manager.hold() and manager.state == node.COPYING and not manager.hold()
    manager.start()  # The tray or a timer must not start a node in the middle of a Quick sync.
    assert manager.state == node.COPYING
    manager.release()
    assert manager.state == node.STOPPED and manager.copy is None
    manager.state = node.FAILED
    manager.hold()
    manager.release()
    assert manager.state == node.FAILED


def test_the_time_left_counts_seconds_then_minutes():
    from htnd_gui.ui.status_page import time_left

    assert time_left(0.2) == "1 s" and time_left(41.3) == "42 s" and time_left(59.0) == "59 s"
    assert time_left(60) == "1 min 00 s" and time_left(192) == "3 min 12 s"
