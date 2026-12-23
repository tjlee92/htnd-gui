"""The About screen: what the app is, who provides what it uses, where to find things, and what it contacts online."""

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

import htnd_gui
from htnd_gui.settings import Settings
from htnd_gui.ui import logos
from htnd_gui.ui.icon import make_icon
from htnd_gui.ui.widgets import card, label

DISCORD_URL = "https://discord.gg/mtVfyFfMZq"
HTND_URL = "https://github.com/HoosatNetwork/HTND"
WALLET_URL = "https://github.com/tjlee92/htn-gui-wallet"
HOOSAT_URL = "https://hoosat.network/"
EXPLORER_EU_URL = "https://explorer-eu.hoosat.network/"
EXPLORER_NZ_URL = "https://explorer-nz.hoosat.network/"
HOOSATWORLD_URL = "https://hoosatworld.net/"
NODE_MANAGER_URL = "https://hoosatworld.net/#run-node"

BLURB = "A Windows application for running a Hoosat node without the command line. It downloads htnd from the official Hoosat releases and runs it unchanged."
PRIVACY = (
    "HTND-gui has no account, no servers of its own and no tracking. It contacts GitHub every hour to check for a newer htnd, and to download it, "
    "and quicksync.hoosatworld.net to offer Quick sync (the Offer Quick sync setting turns this off)."
)
LICENCE = "HTND-gui is free software under the GNU General Public License, version 3."


def version_line(settings: Settings) -> str:
    """The version of this app and which htnd it runs."""
    if settings.htnd_version and settings.htnd_exe().is_file():
        htnd = f"htnd {settings.htnd_version} installed"
    else:
        htnd = "htnd is not installed"
    return f"Version {htnd_gui.__version__}  ·  {htnd}"


def open_link(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def _link_button(text: str, url: str) -> QPushButton:
    """A button that opens a web page in the browser. The arrow says it leaves the app."""
    widget = QPushButton(f"{text}  ↗")
    widget.setObjectName("linkButton")
    widget.setFixedHeight(30)
    widget.setToolTip(url)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(lambda: open_link(url))
    return widget


def _pill(text: str, url: str, logo: str, name: str) -> QPushButton:
    """A GitHub or Discord button in that site's own colours, with its logo."""
    widget = QPushButton(f" {text}")
    widget.setObjectName(name)
    widget.setFixedHeight(30)
    widget.setIcon(QIcon(logos.pixmap(logo)))
    widget.setIconSize(QSize(15, 15))
    widget.setToolTip(url)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(lambda: open_link(url))
    return widget


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


def _row(title: str, text: str, *buttons: QPushButton) -> QWidget:
    """One line of a list: a bold title with a line of text under it, and its buttons on the right."""
    row = QWidget()
    row.setStyleSheet("background: transparent;")  # The card's colour shows through.
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 8, 0, 8)
    layout.setSpacing(10)
    words = QVBoxLayout()
    words.setSpacing(2)
    words.addWidget(label(title, "appName"))
    words.addWidget(label(text, "hint", wrap=True))
    layout.addLayout(words, 1)
    for item in buttons:
        layout.addWidget(item, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _list(title: str, rows: list[QWidget]) -> QFrame:
    box = card()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(22, 8, 22, 6)
    layout.setSpacing(0)
    layout.addWidget(label(title.upper(), "caps"))
    layout.addSpacing(4)
    for index, row in enumerate(rows):
        if index:
            layout.addWidget(_rule())
        layout.addWidget(row)
    return box


class AboutPage(QScrollArea):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(40, 22, 40, 18)
        page.setSpacing(14)

        head = card()
        head_layout = QHBoxLayout(head)
        head_layout.setContentsMargins(22, 18, 22, 18)
        head_layout.setSpacing(18)
        self.icon = label()
        head_layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label("HTND-gui", "aboutTitle"))
        self.version = label("", "muted")
        words.addWidget(self.version)
        words.addSpacing(6)
        words.addWidget(label(BLURB, wrap=True))
        words.addSpacing(8)
        pills = QHBoxLayout()
        pills.setSpacing(8)
        pills.addWidget(_pill("Official HTND", HTND_URL, logos.GITHUB, "githubPill"))
        pills.addWidget(_pill("Discord", DISCORD_URL, logos.DISCORD, "discordPill"))
        pills.addStretch()
        words.addLayout(pills)
        head_layout.addLayout(words, 1)
        page.addWidget(head)

        page.addWidget(_list("Credits", [
            _row("Quick sync", "The node data that Quick sync downloads is provided by HOOSATWORLD (hoosatworld.net), built by Chargn.",
                 _link_button("Website", HOOSATWORLD_URL)),
        ]))
        page.addWidget(_list("Links", [
            _row("Hoosat Network", "Official website and block explorers",
                 _link_button("Website", HOOSAT_URL), _link_button("Explorer EU", EXPLORER_EU_URL), _link_button("Explorer NZ", EXPLORER_NZ_URL)),
            _row("Official HTND", "Source code and releases of htnd, the Hoosat node program", _link_button("GitHub", HTND_URL)),
            _row("Hoosat GUI Wallet", "A separate wallet app for Hoosat: view your balance and send", _link_button("GitHub", WALLET_URL)),
            _row("All-in-One Node Manager", "Node, bridge, wallet and mining in one app, by Chargn of HOOSATWORLD",
                 _link_button("Website", NODE_MANAGER_URL)),
        ]))
        page.addWidget(label(PRIVACY, "note", wrap=True))
        page.addWidget(label(LICENCE, "note", wrap=True))
        page.addStretch()
        self.refresh()

    def refresh(self) -> None:
        """What changes while the app runs: the accent colour in the icon, and which htnd is installed."""
        self.icon.setPixmap(make_icon().pixmap(72, 72))
        self.version.setText(version_line(self.settings))

    def showEvent(self, event) -> None:
        self.refresh()
        super().showEvent(event)

