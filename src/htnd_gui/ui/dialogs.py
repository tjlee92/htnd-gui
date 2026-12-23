"""Questions put to the user, in the same look as the rest of the app."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QVBoxLayout, QWidget

from htnd_gui.ui.widgets import button, card, label


def ask(parent: QWidget | None, title: str, text: str, choices: list[tuple[str, str, str]], footer: str = "") -> str | None:
    """Show a question with buttons. See ask_with_tick for the same with a tick box."""
    return ask_with_tick(parent, title, text, choices, None, footer)[0]


def ask_with_tick(
    parent: QWidget | None, title: str, text: str, choices: list[tuple[str, str, str]], tick_text: str | None, footer: str = ""
) -> tuple[str | None, bool]:
    """Show a question with buttons, and a tick box under the text if `tick_text` is given. `choices` is (key, words, style) with style "", "primary" or "accentOutline".
    `footer` is a further paragraph in rich text, whose links open in the browser.

    Returns (the key of the button pressed or None if the dialog was closed with Escape, whether the box is ticked).
    """
    dialog = QDialog(parent)
    dialog.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
    dialog.setModal(True)
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 0)
    frame = card()
    outer.addWidget(frame)
    column = QVBoxLayout(frame)
    column.setContentsMargins(24, 22, 24, 20)
    column.setSpacing(0)
    heading = label(title, "h")
    heading.setStyleSheet("font-size: 19px; font-weight: 600;")
    body = label(text, "muted", wrap=True)
    body.setMinimumWidth(440)
    column.addWidget(heading)
    column.addSpacing(10)
    column.addWidget(body)
    if footer:
        under = label(footer, "muted", wrap=True)
        under.setTextFormat(Qt.TextFormat.RichText)
        under.setOpenExternalLinks(True)
        column.addSpacing(14)
        column.addWidget(under)
    tick = None
    if tick_text:
        column.addSpacing(14)
        tick = QCheckBox(tick_text)
        column.addWidget(tick)
    column.addSpacing(20)
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addStretch()
    result: list[str | None] = [None]

    def choose(key: str) -> None:
        result[0] = key
        dialog.accept()

    for key, words, style in choices:
        pressed = button(words, style or None)
        pressed.clicked.connect(lambda _=False, k=key: choose(k))
        row.addWidget(pressed)
        if style == "primary":
            pressed.setDefault(True)
    column.addLayout(row)
    dialog.exec()
    return result[0], bool(tick and tick.isChecked())
