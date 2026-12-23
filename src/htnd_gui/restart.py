"""When to restart a node that stopped for outside reasons, and when to give up.

A fault that repeats, such as a damaged database, would otherwise restart forever. The waits grow, and
after the last one the app stops trying and shows the error. A node that then runs for a good while has
earned a fresh set of tries.
"""

import time
from collections.abc import Callable

DELAYS = (10, 30, 60, 60, 60)  # Seconds to wait before each try.
STABLE_AFTER = 600  # Seconds of running after which earlier failures are forgotten.


class RestartPolicy:
    def __init__(
        self,
        delays: tuple[int, ...] = DELAYS,
        stable_after: float = STABLE_AFTER,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.delays = delays
        self.stable_after = stable_after
        self.clock = clock
        self.attempts = 0
        self.started_at: float | None = None

    @property
    def limit(self) -> int:
        return len(self.delays)

    def node_started(self) -> None:
        self.started_at = self.clock()

    def user_started(self) -> None:
        """A start the user asked for begins with a clean record."""
        self.attempts = 0

    def next_delay(self) -> int | None:
        """Seconds to wait before restarting after an unexpected stop, or None to give up."""
        if self.started_at is not None and self.clock() - self.started_at >= self.stable_after:
            self.attempts = 0
        if self.attempts >= len(self.delays):
            return None
        delay = self.delays[self.attempts]
        self.attempts += 1
        return delay
