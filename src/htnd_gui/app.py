"""Starts the app."""

import sys

from PySide6.QtWidgets import QApplication

from htnd_gui import node, paths
from htnd_gui import settings as settings_module
from htnd_gui.single_instance import SingleInstance
from htnd_gui.ui import theme
from htnd_gui.ui.icon import make_icon
from htnd_gui.ui.main_window import MainWindow


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("HTND-gui")
    app.setDesktopFileName("htnd-gui")  # Linux: matches the menu entry that install.sh writes, so the window gets its icon.
    app.setQuitOnLastWindowClosed(False)  # The tray keeps the app alive while the window is hidden.

    single = SingleInstance(paths.home())
    if not single.claim():
        return 0  # Another copy is running and has been asked to show itself.

    settings = settings_module.load()
    theme.apply(settings.theme)
    app.setStyleSheet(theme.STYLE)
    app.setWindowIcon(make_icon())
    manager = node.NodeManager(lambda: settings)
    window = MainWindow(settings, manager, lambda: settings_module.save(settings))
    single.on_show_requested(window.bring_forward)
    window.show()
    if window.setup_complete():
        if settings.start_on_launch:
            window.flow.start()  # Offers Quick sync first where the node data is missing or over a day old.
        else:
            manager.look_for_running_node()
    code = app.exec()
    single.release()
    return code
