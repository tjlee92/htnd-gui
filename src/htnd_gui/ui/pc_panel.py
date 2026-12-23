"""The "This PC" panel: processor, memory and disk, with the node's share, and the soft limits under them."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from htnd_gui import system
from htnd_gui.diskwatch import drive_line
from htnd_gui.settings import Settings
from htnd_gui.sysstats import GB, PcStats, suggested_limit_gb
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import Meter, button, label


def gb_text(value: float) -> str:
    return f"{value:.1f}" if value < 100 else f"{value:,.0f}"


def size_text(value: float) -> str:
    """Bytes as a short, human figure."""
    gb = value / GB
    if gb >= 1000:
        return f"{gb / 1024:.1f} TB"
    if gb < 1:
        return f"{value / 1024**2:.0f} MB"
    return f"{gb_text(gb)} GB"


def dot(colour: str) -> str:
    return f'<span style="color:{colour}">■</span>&nbsp;'


class _Section(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(6)
        top = QHBoxLayout()
        self.title = label(title)
        self.value = label("–")
        self.value.setStyleSheet("font-size: 15px; font-weight: 600; background: transparent;")
        top.addWidget(self.title)
        top.addStretch()
        top.addWidget(self.value)
        self.column.addLayout(top)
        self.meter = Meter()
        self.column.addWidget(self.meter)
        sub = QHBoxLayout()
        self.left = label("", "note")
        self.right = label("", "note")
        sub.addWidget(self.left)
        sub.addStretch()
        sub.addWidget(self.right)
        self.column.addLayout(sub)

    def add_limit(self, words: str, placeholder: str) -> QLineEdit:
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.addWidget(label(words, "note"))
        row.addStretch()
        field = QLineEdit()
        field.setObjectName("limit")
        field.setFixedWidth(74)
        field.setAlignment(Qt.AlignmentFlag.AlignRight)
        field.setPlaceholderText(placeholder)
        validator = QDoubleValidator(0.0, 100000.0, 1)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        field.setValidator(validator)
        row.addWidget(field)
        row.addWidget(label("GB", "note"))
        self.column.addLayout(row)
        self.note = label("", "note", wrap=True)
        self.note.hide()
        self.column.addWidget(self.note)
        return field


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


class PcPanel(QFrame):
    limits_changed = Signal(float, float)  # Memory limit and disk warning in GB. 0 means automatic, and off.

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 12, 18, 12)
        column.setSpacing(9)
        column.addWidget(label("THIS PC", "caps"))
        self.cpu = _Section("CPU")
        self.memory = _Section("Memory")
        self.disk = _Section("Drive")
        self.memory_field = self.memory.add_limit("Soft limit for htnd", "Auto")
        self.disk_field = self.disk.add_limit("Warn above", "Off")
        for index, section in enumerate((self.cpu, self.memory, self.disk)):
            if index:
                column.addWidget(_rule())
            column.addWidget(section)
        # The suggested limit, under the box. It goes away once the box holds it.
        self.suggest = QWidget()
        suggest_row = QHBoxLayout(self.suggest)
        suggest_row.setContentsMargins(0, 0, 0, 0)
        self.suggest_text = label("", "note", wrap=True)
        self.suggest_use = button("Use", "link")
        suggest_row.addWidget(self.suggest_text, 1)
        suggest_row.addWidget(self.suggest_use)
        self.suggest.hide()
        self.memory.column.insertWidget(self.memory.column.indexOf(self.memory.note), self.suggest)
        self.suggest_use.clicked.connect(self._use_suggestion)
        self._suggestion: int | None = None
        self._ram_total: int | None = None
        self._refused = ""
        self._locked = False  # While a node is running: htnd reads the limit only when it starts.
        self.memory_field.editingFinished.connect(self._edited)
        self.disk_field.editingFinished.connect(self._edited)
        self._shown: tuple[float, float] = (0.0, 0.0)

    def _edited(self) -> None:
        def number(field: QLineEdit) -> float:
            try:
                return max(0.0, float(field.text().replace(",", ".")))
            except ValueError:
                return 0.0

        memory, disk = number(self.memory_field), number(self.disk_field)
        if self._locked and memory != self._shown[0]:  # Typed just as the node started: put the saved value back.
            memory = self._shown[0]
            self.memory_field.setText(f"{memory:g}" if memory > 0 else "")
        if self._ram_total and memory * GB > self._ram_total * 1.02:  # More than the PC has: refuse, and say why.
            self._refused = f"{memory:g} GB is more than this PC has ({self._ram_total / GB:.0f} GB). The limit was not changed."
            memory = self._shown[0]
            self.memory_field.setText(f"{memory:g}" if memory > 0 else "")
        elif memory != self._shown[0]:
            self._refused = ""
        if (memory, disk) != self._shown:
            self._shown = (memory, disk)
            self.limits_changed.emit(memory, disk)

    def _use_suggestion(self) -> None:
        if self._suggestion and not self._locked:
            self.memory_field.setText(str(self._suggestion))
            self._edited()

    def show_limits(self, settings: Settings) -> None:
        """Put the saved limits in the boxes, unless the user is typing in one."""
        for field, value in ((self.memory_field, settings.memory_limit_gb), (self.disk_field, settings.disk_warn_gb)):
            if not field.hasFocus():
                field.setText(f"{value:g}" if value > 0 else "")
        self._shown = (settings.memory_limit_gb, settings.disk_warn_gb)

    def update_stats(self, stats: PcStats | None, settings: Settings, running_limit_mb: int | None, node_active: bool) -> None:
        if stats is None:
            return
        accent = theme.ACCENT

        # Processor.
        self.cpu.value.setText(f"{stats.cpu:.0f}%")
        node_cpu = stats.node_cpu or 0.0
        self.cpu.meter.set_values(100, stats.cpu, node_cpu)
        self.cpu.left.setText(dot(accent) + (f"htnd {node_cpu:.0f}%" if stats.node_cpu is not None else "htnd not running"))
        self.cpu.right.setText(dot("#5b5b63") + f"Other programs {max(0.0, stats.cpu - node_cpu):.0f}%")

        # Memory. The tick is the limit the user set, or else the one htnd chose for itself.
        total_gb = stats.ram_total / GB
        node_gb = (stats.node_ram or 0) / GB
        self.memory.value.setText(f"{gb_text(stats.ram_used / GB)} of {total_gb:.0f} GB")
        auto_gb = running_limit_mb / 1024 if running_limit_mb else None
        limit_gb = settings.memory_limit_gb if settings.memory_limit_gb > 0 else auto_gb
        self.memory.meter.set_values(total_gb, stats.ram_used / GB, node_gb, limit_gb)
        self.memory.left.setText(dot(accent) + (f"htnd {gb_text(node_gb)} GB" if stats.node_ram is not None else "htnd not running"))
        self.memory.right.setText(f"Available {gb_text(stats.ram_available / GB)} GB")
        self.memory_field.setPlaceholderText(f"Auto ({auto_gb:.0f})" if auto_gb else "Auto")
        self._ram_total = stats.ram_total
        self._locked = node_active
        self.memory_field.setEnabled(not node_active)
        self.suggest_use.setEnabled(not node_active)
        self._suggestion = suggested_limit_gb(stats.ram_total)
        installed = round(total_gb)
        if self._suggestion is None:
            self.suggest_text.setText(f"This PC has {installed} GB of RAM, less than 16 GB, so there is no suggested limit. Leave it on Auto.")
            self.suggest.setVisible(True)
            self.suggest_use.setVisible(False)
        else:
            self.suggest_text.setText(f"Suggested for this PC: {self._suggestion} GB ({installed} GB installed)")
            self.suggest.setVisible(abs(settings.memory_limit_gb - self._suggestion) > 0.01)
            self.suggest_use.setVisible(True)
        notes = []
        if self._refused:
            notes.append(self._refused)
        safe_gb = self._suggestion if self._suggestion else total_gb / 2
        if settings.memory_limit_gb > safe_gb + 0.01:
            notes.append(f"Above the safe limit for this PC: little room is left for {system.SYSTEM_NAME} and other programs.")
        if limit_gb and stats.node_ram is not None and node_gb > limit_gb:
            notes.append("htnd is using more than this limit. It keeps running, because the limit is a soft limit.")
        if node_active:
            notes.append("Stop the node to change the memory limit. htnd reads it only when it starts.")
        self._note(self.memory, notes, warn=bool(notes) and not notes[0].startswith("Stop the node"))

        # Disk.
        used = stats.disk_total - stats.disk_free
        self.disk.title.setText(f"Drive {stats.disk_label}")
        self.disk.value.setText(f"{size_text(stats.disk_free)} free")
        data = stats.data_bytes or 0
        warn_bytes = settings.disk_warn_gb * GB
        self.disk.meter.set_values(stats.disk_total, used, data, warn_bytes if warn_bytes > 0 else None)
        self.disk.left.setText(dot(accent) + (f"htnd data {size_text(data)}" if stats.data_bytes is not None else "htnd data: measuring…"))
        self.disk.right.setText(f"of {size_text(stats.disk_total)}")
        notes = []
        if warn_bytes > 0 and data > warn_bytes:
            notes.append("The node data is above this limit. htnd cannot limit its own size, so this is only a warning.")
        if stats.disk_free < drive_line(stats.disk_total):  # The same line as the warning strip and notification.
            notes.append(f"Only {size_text(stats.disk_free)} is free on {stats.disk_label}.")
        self._note(self.disk, notes, warn=True)

    @staticmethod
    def _note(section: _Section, notes: list[str], warn: bool) -> None:
        section.note.setVisible(bool(notes))
        section.note.setText(" ".join(notes))
        section.note.setStyleSheet(f"color: {theme.WARN if warn else theme.DIM}; font-size: 12px; background: transparent;")
