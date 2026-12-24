import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from htnd_gui.single_instance import SHOW_REQUEST_NAME, SingleInstance  # noqa: E402


def test_the_show_request_file_exists_only_while_the_app_runs(tmp_path):
    QApplication.instance() or QApplication([])  # The watcher needs an application.
    first = SingleInstance(tmp_path)
    assert first.claim()
    first.on_show_requested(lambda: None)
    assert (tmp_path / SHOW_REQUEST_NAME).exists()  # Needed so it can be watched.
    first.release()
    assert not (tmp_path / SHOW_REQUEST_NAME).exists()
    assert not (tmp_path / "instance.lock").exists()


def test_a_second_copy_asks_the_first_and_leaves_the_file_to_it(tmp_path):
    QApplication.instance() or QApplication([])  # The watcher needs an application.
    first = SingleInstance(tmp_path)
    assert first.claim()
    first.on_show_requested(lambda: None)
    second = SingleInstance(tmp_path)
    assert not second.claim()
    second.release()  # The second copy never made the file, so it does not remove it.
    assert (tmp_path / SHOW_REQUEST_NAME).exists()
    first.release()
    assert not (tmp_path / SHOW_REQUEST_NAME).exists()
