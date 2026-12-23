"""When to tell the user about disk trouble: the node's data is over the limit they set, or the drive is nearly full.

htnd cannot cap its own size, so these are only warnings. Each is said once when it starts, and again after a day if it is
still there. It is not said again until the figure is clearly back to normal, so a size hovering around the limit does not
nag. While the trouble lasts, the window shows a strip that the user can dismiss; a dismissed strip comes back only with the
next occurrence.
"""

from htnd_gui.sysstats import GB

REMIND_AFTER = 24 * 3600.0  # Seconds.
DATA_CLEAR_BELOW = 0.95  # Share of the limit the data must fall to before it counts as back to normal.
DRIVE_MIN_FREE = 5 * GB
DRIVE_MIN_SHARE = 0.05  # Of the whole drive; the larger of the two is the line.
DRIVE_CLEAR_ABOVE = 1.25  # Share of that line the free space must rise to.


class Alarm:
    """One kind of trouble: whether it is there, whether the user dismissed the strip, and when it was last announced."""

    def __init__(self, remind_after: float = REMIND_AFTER) -> None:
        self.remind_after = remind_after
        self.active = False
        self.dismissed = False
        self._told_at: float | None = None

    def reset(self) -> None:
        """Forget everything, for when the user changes the limit."""
        self.active = self.dismissed = False
        self._told_at = None

    def dismiss(self) -> None:
        self.dismissed = True

    @property
    def showing(self) -> bool:
        return self.active and not self.dismissed

    def update(self, over: bool, clear: bool, now: float) -> bool:
        """Say what the latest reading is. `over` is trouble now; `clear` is clearly back to normal.
        Returns True when the user should be told (a notification). `now` is any steadily rising clock, in seconds."""
        self.active = over
        if over:
            if self._told_at is None or now - self._told_at >= self.remind_after:
                self._told_at = now
                return True
        elif clear:
            self.dismissed = False
            self._told_at = None
        return False


class DataWatch:
    """The node's data folder against the limit the user set. 0 means no limit."""

    def __init__(self, remind_after: float = REMIND_AFTER) -> None:
        self.alarm = Alarm(remind_after)

    def update(self, data_bytes: int | None, limit_gb: float, now: float) -> bool:
        if limit_gb <= 0:
            self.alarm.reset()
            return False
        if data_bytes is None:
            return False  # The size could not be read this time; say nothing, change nothing.
        limit = limit_gb * GB
        return self.alarm.update(data_bytes > limit, data_bytes < limit * DATA_CLEAR_BELOW, now)


def drive_line(total: int) -> float:
    """Free space under which a drive counts as nearly full: 5 GB, or 5% of the drive if that is more."""
    return max(float(DRIVE_MIN_FREE), DRIVE_MIN_SHARE * total)


class DriveWatch:
    """The free space on the drive that holds the node's data."""

    def __init__(self, remind_after: float = REMIND_AFTER) -> None:
        self.alarm = Alarm(remind_after)

    def update(self, free: int, total: int, now: float) -> bool:
        line = drive_line(total)
        return self.alarm.update(free < line, free > line * DRIVE_CLEAR_ABOVE, now)
