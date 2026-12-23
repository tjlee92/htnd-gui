"""The "newer htnd is available" strip, and the Log's shortened hashes. Nothing here reaches the internet."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from htnd_gui import download, node, paths, settings  # noqa: E402
from htnd_gui.system import EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.ui import log_page, main_window, theme  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    theme.apply("amber")
    paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
    for name in (f"htnd{EXE}", f"htnctl{EXE}"):
        (paths.managed_bin_dir() / name).write_bytes(b"x")
    s = settings.Settings(setup_done=True, htnd_version="v2.19.3")
    saved = []
    w = main_window.MainWindow(s, node.NodeManager(lambda: s), lambda: saved.append(s.update_dismissed), update_checks=False)
    w.saved = saved
    yield w
    w._quitting = True
    w.tray.hide()
    app.processEvents()


def release(tag: str) -> download.Release:
    return download.Release(tag, "x.zip", "", 53_000_000, "0")


def test_the_strip_shows_for_a_newer_release_only(window):
    window._release_found(release("v2.19.3"))
    assert window.update_strip.isHidden()  # The same version: nothing to say.
    window._release_found(release("v2.19.2"))
    assert window.update_strip.isHidden()  # Older than the installed copy.
    window._release_found(release("v2.20.0"))
    assert not window.update_strip.isHidden()
    assert window.update_strip.title.text() == "htnd v2.20.0 is available"
    assert "You are using v2.19.3" in window.update_strip.detail.text()


def test_dismissing_hides_it_until_a_newer_release(window):
    window._release_found(release("v2.20.0"))
    window._dismiss_update()
    assert window.update_strip.isHidden() and window.settings.update_dismissed == "v2.20.0" and window.saved  # Kept for next time.
    window._release_found(release("v2.20.0"))
    assert window.update_strip.isHidden()
    window._release_found(release("v2.20.1"))
    assert not window.update_strip.isHidden()


def test_the_strip_goes_once_the_new_version_is_installed_or_unknown(window):
    window._release_found(release("v2.20.0"))
    window.settings.htnd_version = "v2.20.0"  # What the settings page records after an install.
    window.settings_page.htnd_changed.emit()
    assert window.update_strip.isHidden()
    window.settings.htnd_version = ""  # Not known: nothing is claimed.
    window._refresh_update_strip()
    assert window.update_strip.isHidden()


def test_a_missing_htnd_shows_no_strip(window):
    paths.managed_bin_dir().joinpath(f"htnd{EXE}").unlink()
    window._release_found(release("v2.20.0"))
    assert window.update_strip.isHidden()


def test_long_hashes_are_shortened_for_the_log_only():
    block = "d92a1351" + "0" * 48 + "75d93a17"
    line = f"2026-12-23 12:14:32.596 [INF] PROT: Accepted block {block} from node 192.168.1.41:42421"
    assert log_page.shorten_hashes(line).endswith("Accepted block d92a1351…75d93a17 from node 192.168.1.41:42421")
    assert log_page.shorten_hashes("Processed 3 blocks in 1.5s, 2026-12-23 12:14:27") == "Processed 3 blocks in 1.5s, 2026-12-23 12:14:27"


def test_start_waits_until_the_app_is_ready_then_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    theme.apply("amber")
    paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
    for name in (f"htnd{EXE}", f"htnctl{EXE}"):
        (paths.managed_bin_dir() / name).write_bytes(b"x")
    monkeypatch.setattr(main_window.download, "latest_release", lambda: release("v2.19.3"))  # Never the real GitHub.
    s = settings.Settings(setup_done=True, htnd_version="v2.19.3", offer_quick_sync=False)
    manager = node.NodeManager(lambda: s)
    starts = []
    manager.start = lambda **options: starts.append(options)
    w = main_window.MainWindow(s, manager, lambda: None, update_checks=True)
    try:
        assert not w.ready and w.flow.waiting and w.status.waiting and not w.toggle_action.isEnabled()
        w.flow.start()  # Such as "Start the node when HTND-gui opens".
        w.flow.normal_sync()
        w.flow.clean_sync()
        assert starts == []  # Nothing starts while the app gets ready.
        w._got_ready("stats")
        w._got_ready("version")
        assert starts == [] and not w.ready  # GitHub has not answered yet.
        w._got_ready("update")
        assert w.ready and not w.flow.waiting and not w.status.waiting and w.toggle_action.isEnabled()
        assert starts == [{}]  # The start that was asked for meanwhile, once.
        w._got_ready("update")
        assert starts == [{}]
    finally:
        w._quitting = True
        w.tray.hide()
        app.processEvents()


def test_the_wait_ends_by_itself_and_is_skipped_for_a_first_run(tmp_path, monkeypatch):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    theme.apply("amber")
    monkeypatch.setattr(main_window.download, "latest_release", lambda: release("v2.19.3"))
    s = settings.Settings()  # No htnd yet: the first-run screen, nothing to wait for.
    w = main_window.MainWindow(s, node.NodeManager(lambda: s), lambda: None, update_checks=True)
    assert w.ready and not w.flow.waiting
    w._quitting = True
    w.tray.hide()
    paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
    for name in (f"htnd{EXE}", f"htnctl{EXE}"):
        (paths.managed_bin_dir() / name).write_bytes(b"x")
    s2 = settings.Settings(setup_done=True)
    w2 = main_window.MainWindow(s2, node.NodeManager(lambda: s2), lambda: None, update_checks=True)
    try:
        assert not w2.ready
        w2._become_ready()  # What the 8 second limit does when something never answers.
        assert w2.ready and not w2.flow.waiting
    finally:
        w2._quitting = True
        w2.tray.hide()
        app.processEvents()


def test_the_window_remembers_the_size_the_user_gave_it(tmp_path, monkeypatch):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    theme.apply("amber")
    saved = []

    class Screen:  # The offscreen test platform has a tiny screen; pretend this one is a normal monitor.
        def availableGeometry(self):
            from PySide6.QtCore import QRect

            return QRect(0, 0, 1920, 1080)

    monkeypatch.setattr(main_window.QGuiApplication, "primaryScreen", staticmethod(lambda: Screen()))

    def make(s):
        return main_window.MainWindow(s, node.NodeManager(lambda: s), lambda: saved.append((s.window_width, s.window_height)), update_checks=False)

    s = settings.Settings()
    first = make(s)
    assert (first.width(), first.height()) == (1060, 680) and s.window_width == 0  # Nothing is kept for a window nobody resized.
    first.show()
    app.processEvents()
    first.resize(1200, 720)
    app.processEvents()
    first._remember_size()  # What the timer does a moment after the dragging stops.
    assert (s.window_width, s.window_height) == (1200, 720) and saved[-1] == (1200, 720)
    first._quitting = True
    first.tray.hide()

    second = make(s)
    assert (second.width(), second.height()) == (1200, 720)
    second._quitting = True
    second.tray.hide()

    tiny = settings.Settings(window_width=300, window_height=200)  # Too small to work with: the minimum is used.
    third = make(tiny)
    assert (third.width(), third.height()) == (main_window.MIN_WIDTH, main_window.MIN_HEIGHT)
    third._quitting = True
    third.tray.hide()

    huge = settings.Settings(window_width=90000, window_height=90000)  # From a bigger screen: kept inside this one.
    fourth = make(huge)
    assert (fourth.width(), fourth.height()) == (1920, 1080)
    fourth._quitting = True
    fourth.tray.hide()
    app.processEvents()


def test_the_cycle_theme_keeps_the_icons_moving_when_the_window_is_hidden(window):
    drawn = []
    window.setWindowIcon = lambda icon: drawn.append(icon)
    theme.apply("cycle")
    try:
        assert not window.isVisible()  # The window was never shown: only the icons can follow the colour.
        for _ in range(10):
            window._cycle_tick()
        assert len(drawn) == 10 // main_window.ICON_EVERY_FRAMES
    finally:
        theme.apply("amber")


def test_minimizing_to_the_tray_only_hides_the_window_when_there_is_a_tray(window, monkeypatch):
    """Some Linux desktops have no tray. A window hidden there could never be brought back, so it is minimized."""
    from PySide6.QtWidgets import QSystemTrayIcon

    window.show()
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
    window._to_tray()
    assert window.isVisible() and window.isMinimized()
    window.showNormal()
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    window._to_tray()
    assert not window.isVisible()
