"""The Graphite look, and the colour themes the user can choose between.

A theme changes the accent colour (the ring, tabs, buttons and bars), the colour of "done", and how strongly
things glow. Everything else is fixed. Amber stays the colour of warnings and waiting in every theme, and red
of errors and stopping, so a green accent never has to stand for "working" and "done" at once: working is a
part-filled arc, done is a full ring with a tick.
"""

import colorsys
from dataclasses import dataclass

BG = "#1b1b1d"
PANEL = "#242427"
LINE = "#37373c"
FG = "#ececee"
DIM = "#98989f"
BAD = "#e5736b"
WARN = "#f2a93b"  # Warnings and waiting, in every theme.
FIELD = "#161618"
CONSOLE = "#121214"

FONT = "Segoe UI"


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    accent: str
    ok: str  # The colour of "done": the ring when synchronised, ticks.
    glow: float  # 1 is a soft halo. Above that, a layered glow like a neon tube.


THEMES: dict[str, Theme] = {
    theme.key: theme
    for theme in (
        Theme("amber", "Amber", "#f2a93b", "#6cc58a", 1.0),
        Theme("neon", "Neon green", "#39ff14", "#39ff14", 2.4),
        Theme("lime", "Lime", "#8be83a", "#8be83a", 1.0),
        Theme("owl", "Owl yellow-green", "#c8f850", "#c8f850", 1.2),
        Theme("ice", "Ice blue", "#4fc3f7", "#6cc58a", 1.3),
        Theme("indigo", "Indigo", "#7c8cff", "#6cc58a", 1.2),
        Theme("violet", "Violet", "#b388ff", "#6cc58a", 1.3),
        Theme("pink", "Hot pink", "#ff5fa8", "#6cc58a", 1.4),
        Theme("cyan", "Electric cyan", "#00e5ff", "#6cc58a", 2.4),
        Theme("magenta", "Magenta", "#ff2bd6", "#6cc58a", 2.4),
        # Not a fixed colour: advance() moves it round the hues. The values here are where it starts.
        Theme("cycle", "Cycle", "#7cf2ff", "#7cf2ff", 1.9),
    )
}
DEFAULT = "amber"
CYCLE = "cycle"
CYCLE_SECONDS = 14.0  # One full turn round the colour wheel.

# The current theme. Set by apply().
KEY = DEFAULT
ACCENT = THEMES[DEFAULT].accent
OK = THEMES[DEFAULT].ok
GLOW = THEMES[DEFAULT].glow
ON_ACCENT = BG  # Text on an accent-coloured button.
STYLE = ""
CYCLING = False  # True while the Cycle theme is chosen.


def mix(first: str, second: str, amount: float) -> str:
    """A colour part-way from the first to the second: 0 is the first, 1 is the second."""
    a = [int(first[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def luminance(colour: str) -> float:
    r, g, b = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def apply(key: str) -> Theme:
    """Make this the current theme. An unknown key gives the default."""
    global KEY, ACCENT, OK, GLOW, ON_ACCENT, STYLE, CYCLING
    chosen = THEMES.get(key, THEMES[DEFAULT])
    KEY, ACCENT, OK, GLOW = chosen.key, chosen.accent, chosen.ok, chosen.glow
    CYCLING = chosen.key == CYCLE
    ON_ACCENT = BG if luminance(ACCENT) > 0.35 else "#ffffff"
    STYLE = build_style()
    return chosen


def cycle_colour(seconds: float) -> str:
    """The Cycle theme's colour at a moment: the hue turns steadily, bright and not too pale."""
    red, green, blue = colorsys.hsv_to_rgb((seconds / CYCLE_SECONDS) % 1.0, 0.68, 1.0)
    return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


def advance(seconds: float) -> None:
    """Move the Cycle theme on. Only the colours change; call restyle() to bring the style sheet up to date."""
    global ACCENT, OK, ON_ACCENT
    if CYCLING:
        ACCENT = OK = cycle_colour(seconds)
        ON_ACCENT = BG if luminance(ACCENT) > 0.35 else "#ffffff"


def restyle() -> str:
    """The style sheet for the colours as they are now."""
    global STYLE
    STYLE = build_style()
    return STYLE


def build_style() -> str:
    hover = mix(ACCENT, "#ffffff", 0.18)
    disabled = mix(ACCENT, BG, 0.62)
    return f"""
* {{ font-family: "{FONT}", sans-serif; font-size: 14px; }}
QWidget {{ background: {BG}; color: {FG}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel#hint {{ color: {DIM}; }}
QLabel#hint {{ font-size: 13px; }}
QLabel#note {{ color: {DIM}; font-size: 12px; }}
QLabel#h {{ font-size: 16px; font-weight: 600; }}
QLabel#bigTitle {{ font-size: 26px; font-weight: 600; }}
QLabel#appName {{ font-weight: 600; }}
QLabel#aboutTitle {{ font-size: 20px; font-weight: 600; }}
QLabel#error {{ color: {BAD}; }}
QLabel#caps {{ color: {DIM}; font-size: 12px; letter-spacing: 1px; }}

#titleBar, #tabBar {{ background: {PANEL}; }}
#titleBar {{ border-bottom: 1px solid {LINE}; }}
#tabBar {{ border-bottom: 1px solid {LINE}; }}
QPushButton#tab {{ background: transparent; border: 0; border-bottom: 3px solid transparent; color: {DIM};
    padding: 10px 18px 8px 18px; border-radius: 0; }}
QPushButton#tab:hover {{ color: {FG}; }}
QPushButton#tab:checked {{ color: {FG}; }}  /* The line under it is painted: see TabButton. */
QPushButton#windowButton, QPushButton#windowCloseButton {{ background: transparent; border: 0; border-radius: 4px; }}
QPushButton#windowButton:hover {{ background: {LINE}; }}
QPushButton#windowCloseButton:hover {{ background: #c42b1c; }}

#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; }}
#card QLabel {{ background: transparent; }}
#banner {{ background: {PANEL}; border: 1px solid {LINE}; border-left: 3px solid {WARN}; border-radius: 6px; }}
#banner QLabel {{ background: transparent; }}
#pill {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 16px; }}
#pill QLabel {{ background: transparent; }}
#console {{ background: {CONSOLE}; border: 1px solid {LINE}; border-radius: 6px; }}
#rule {{ background: {LINE}; }}

QPushButton {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; padding: 7px 18px; }}
QPushButton:hover {{ border-color: #55555c; }}
QPushButton:pressed {{ background: {BG}; }}
QPushButton:disabled {{ color: #66666c; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {hover}; border-color: {hover}; }}
QPushButton#primary:disabled {{ background: {disabled}; border-color: {disabled}; color: {BG}; }}
QPushButton#accentOutline {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton#small {{ padding: 3px 12px; font-size: 12px; }}
QPushButton#small:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton#linkButton {{ padding: 0 14px; font-size: 13px; }}
QPushButton#githubPill, QPushButton#discordPill {{ padding: 0 14px; font-size: 13px; font-weight: 600; color: #ffffff; }}
QPushButton#githubPill {{ background: #24292f; border-color: #3b4148; }}
QPushButton#githubPill:hover {{ background: #2f353c; border-color: #55555c; }}
QPushButton#discordPill {{ background: #5865f2; border-color: #5865f2; }}
QPushButton#discordPill:hover {{ background: #6d79f4; border-color: #6d79f4; }}
QPushButton#link {{ background: transparent; border: 0; color: {DIM}; text-decoration: underline; padding: 0; }}
QPushButton#link:hover {{ color: {FG}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 6px;
    padding: 7px 12px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled {{ color: #66666c; }}
QLineEdit#limit {{ padding: 3px 8px; font-size: 13px; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {LINE}; outline: 0; }}
QPlainTextEdit#logView, QTextEdit#logView, QPlainTextEdit#output {{ background: {CONSOLE}; border: 1px solid {LINE};
    font-family: Consolas, monospace; font-size: 12.5px; }}
QPlainTextEdit#logView {{ font-size: 11px; }}

QTableWidget {{ background: transparent; border: 0; gridline-color: {LINE}; outline: 0; }}
QTableWidget::item {{ border-top: 1px solid {LINE}; padding: 4px 6px 4px 0; }}
QHeaderView {{ background: transparent; border: 0; }}
QHeaderView::section {{ background: transparent; color: {DIM}; border: 0; padding: 0 8px 8px 0; font-size: 12px; text-align: left; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #55555c; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 5px; min-width: 30px; }}

QProgressBar {{ background: {LINE}; border: 0; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QToolTip {{ background: {PANEL}; color: {FG}; border: 1px solid {LINE}; padding: 4px 8px; }}
QCheckBox {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {LINE}; border-radius: 4px; background: {FIELD}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {LINE}; }}
QDialog {{ background: {BG}; }}
"""


apply(DEFAULT)
