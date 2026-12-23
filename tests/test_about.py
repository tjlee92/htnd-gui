"""The About screen: what it says about the versions, and that its buttons open the pages they say."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

import htnd_gui  # noqa: E402
from htnd_gui import paths, settings  # noqa: E402
from htnd_gui.system import EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.ui import about_page  # noqa: E402


def test_the_version_line_says_which_htnd_runs(monkeypatch, tmp_path):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    s = settings.Settings()
    assert about_page.version_line(s) == f"Version {htnd_gui.__version__}  ·  htnd is not installed"
    s.htnd_version = "v2.19.3"
    assert "not installed" in about_page.version_line(s)  # The record alone is not enough: the file must be there.
    paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
    (paths.managed_bin_dir() / f"htnd{EXE}").write_bytes(b"x")
    assert about_page.version_line(s).endswith("htnd v2.19.3 installed")


def test_every_button_opens_its_own_https_page(monkeypatch, tmp_path):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(about_page, "open_link", opened.append)
    page = about_page.AboutPage(settings.Settings())
    buttons = page.findChildren(QPushButton)
    assert len(buttons) == 9  # Two logo buttons and seven link buttons.
    for button in buttons:
        assert button.toolTip().startswith("https://")
        button.click()
    assert opened == [button.toolTip() for button in buttons]
    assert about_page.DISCORD_URL in opened and about_page.HTND_URL in opened and about_page.WALLET_URL in opened
    app.processEvents()


def test_the_about_page_names_the_licence(monkeypatch, tmp_path):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    QApplication.instance() or QApplication([])
    page = about_page.AboutPage(settings.Settings())
    texts = [widget.text() for widget in page.findChildren(type(page.version))]
    assert about_page.LICENCE in texts and "GNU General Public License" in about_page.LICENCE
