"""The start choices from end to end: the dialog's answer, the download on its thread, and the start that follows.

The dialogs are answered by the test, the node is never really started, and the copy comes from a server on this PC.
"""

import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402
from fake_quicksync import good_archive  # noqa: E402

from htnd_gui import node, paths, quicksync, settings  # noqa: E402
from htnd_gui.system import EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.ui import start_flow  # noqa: E402


class Window(QWidget):
    closing = False

    def bring_forward(self) -> None:
        pass


class Rig:
    """A StartFlow with its surroundings: what was asked is recorded and answered from `answers`."""

    def __init__(self, monkeypatch, source: quicksync.Source) -> None:
        self.app = QApplication.instance() or QApplication([])
        self.settings = settings.Settings()
        paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
        for name in (f"htnd{EXE}", f"htnctl{EXE}"):  # Not programs: nothing answers, and nothing is started.
            (paths.managed_bin_dir() / name).write_bytes(name.encode())
        self.manager = node.NodeManager(lambda: self.settings)
        self.starts: list[dict] = []
        self.manager.start = lambda **options: self.starts.append(options)
        self.asked: list[tuple[str, str]] = []
        self.answers: list[str | None] = []
        monkeypatch.setattr(start_flow, "ask", self._ask)
        self.window = Window()
        self.flow = start_flow.StartFlow(self.window, self.settings, self.manager, source)
        self.database = quicksync.database_dir(self.settings.data_folder(), "hoosat-mainnet")

    def _ask(self, parent, title, text, choices, footer=""):
        self.asked.append((title, text))
        return self.answers.pop(0)

    def old_data(self, age_days: float = 3) -> None:
        self.database.mkdir(parents=True)
        (self.database / "CURRENT").write_bytes(b"old")
        when = time.time() - age_days * 86400
        os.utime(self.database / "CURRENT", (when, when))

    def wait(self, done, seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while not done():
            assert time.monotonic() < end, f"state {self.manager.state}, asked {self.asked}, starts {self.starts}"
            self.app.processEvents()
            time.sleep(0.01)

    def settled(self) -> None:
        self.wait(lambda: self.manager.state != node.COPYING)


@pytest.fixture
def rig(monkeypatch, tmp_path, server):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path / "home"))

    def make(source: quicksync.Source | None = None) -> Rig:
        return Rig(monkeypatch, source or server(good_archive()).source)

    return make


OFFLINE = quicksync.Source("http://127.0.0.1:1/metadata.json", "http://127.0.0.1:1/archive.tar.gz")


@pytest.mark.parametrize("had_data", [False, True])
def test_accepting_the_offer_downloads_then_starts(rig, had_data):
    r = rig()
    if had_data:
        r.old_data()
    r.answers = ["yes"]
    r.flow.start()
    r.wait(lambda: r.starts)
    assert r.starts == [{"fresh_copy": True}] and (r.database / "CURRENT").read_bytes() == b"new"
    assert r.manager.copy is None and not r.flow.running
    assert ("3 days ago" in r.asked[0][1]) == had_data


@pytest.mark.parametrize("answer, starts", [("no", [{}]), (None, [])])
def test_declining_the_offer_keeps_the_data(rig, answer, starts):
    r = rig()
    r.old_data()
    r.answers = [answer]  # "Normal sync", or Escape.
    r.flow.start()
    r.wait(lambda: r.asked and r.manager.state == node.STOPPED)
    assert r.starts == starts and (r.database / "CURRENT").read_bytes() == b"old"


@pytest.mark.parametrize("why", ["recent data", "offline", "switched off", "testnet"])
def test_when_there_is_no_offer_the_node_just_starts(rig, why):
    r = rig(OFFLINE if why in ("recent data", "offline") else None)
    if why == "recent data":
        r.old_data(age_days=0.5)
    elif why == "switched off":
        r.settings.offer_quick_sync = False
    elif why == "testnet":
        r.settings.network = "testnet"
    r.flow.start()
    r.wait(lambda: r.starts)
    assert r.starts == [{}] and r.asked == []


def test_a_failed_download_shows_the_quick_sync_error(rig, server):
    broken = server(good_archive()[:100_000])
    r = rig(broken.source)
    r.old_data()
    r.answers = ["yes"]
    r.flow.start()
    r.wait(lambda: r.manager.state == node.FAILED)
    failure = r.manager.last_failure
    assert failure.kind == "quick_sync" and "deleted first and cannot be recovered" in failure.detail
    assert r.starts == [] and not r.database.exists()


def test_cancelling_stops_the_download_and_starts_nothing(rig, server):
    slow = server(good_archive())
    slow.pause = threading.Event()
    r = rig(slow.source)
    r.answers = ["yes", "yes"]  # Quick sync, then "Cancel Quick sync".
    r.flow.start()
    r.wait(lambda: r.manager.copy and r.manager.copy.step == quicksync.DOWNLOADING)
    r.flow.cancel()
    slow.pause.set()
    r.settled()
    assert r.asked[-1][0] == "Cancel Quick sync?"
    assert r.manager.state == node.STOPPED and r.starts == [] and not r.database.exists()


def test_a_cancel_that_comes_too_late_still_does_not_start_the_node(rig):
    r = rig()

    def answer_after_it_has_finished(parent, title, text, choices, footer=""):
        if title == "Cancel Quick sync?":
            QThreadPool.globalInstance().waitForDone()  # Done, but the screen has not heard yet.
        return "yes"

    r.flow.start()
    start_flow.ask = answer_after_it_has_finished  # Undone by monkeypatch, which set `ask` for this test.
    r.wait(lambda: r.flow.running)
    r.flow.cancel()
    r.settled()
    assert r.starts == [] and r.manager.state == node.STOPPED


def test_quick_sync_from_the_menu_asks_even_with_recent_data(rig):
    r = rig()
    r.old_data(age_days=0.1)
    r.answers = ["yes"]
    r.flow.quick_sync()
    r.wait(lambda: r.starts)
    assert "deletes the current node data" in r.asked[0][1] and (r.database / "CURRENT").read_bytes() == b"new"


def test_quick_sync_from_the_menu_says_when_the_server_is_away(rig):
    r = rig(OFFLINE)
    r.old_data()
    r.manager.state = node.FAILED
    r.answers = ["ok"]
    r.flow.quick_sync()
    r.wait(lambda: r.asked and r.manager.state == node.FAILED)
    assert r.asked[0][0] == "Quick sync is not available" and "has not been changed" in r.asked[0][1]
    assert (r.database / "CURRENT").read_bytes() == b"old"


@pytest.mark.parametrize("answer, starts", [("yes", [{"clean": True}]), ("no", [])])
def test_clean_sync_warns_first(rig, answer, starts):
    r = rig(OFFLINE)
    r.old_data()
    r.answers = [answer]
    r.flow.clean_sync()
    r.wait(lambda: r.asked)
    assert r.starts == starts and "cannot be recovered" in r.asked[0][1]
