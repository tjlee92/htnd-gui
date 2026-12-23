"""Reads htnd's log lines. They are the only source of sync progress.

The lines come from app/protocol/flows/v11/blockrelay in the HTND source. A node the app did not
start gives no log lines, so for such a node there is no percentage.
"""

import re
from dataclasses import dataclass, replace

LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?) \[([A-Z]{3})\] (.*)$")
HEADERS = re.compile(r"IBD: Processed (\d+) block headers \((\d+)%\)")
BLOCKS = re.compile(r"IBD: Processed (\d+) blocks \((\d+)%\)")
RESOLVING = re.compile(r"Resolving virtual\. Estimated progress: (\d+)%")

# The steps shown under the ring, in the order they happen on a first sync, as watched on a real mainnet node
# (htnd 2.19.3). A node that is only catching up skips the first and third.
STEPS = ("Preparing", "Headers", "Balances", "Blocks", "Finishing")
LABELS = ("Preparing", "Downloading headers", "Getting balances", "Downloading blocks", "Finishing")


@dataclass(frozen=True)
class Progress:
    step: int = -1  # Index into STEPS, or -1 before any step is seen.
    percent: int | None = None  # Of the current step, when htnd gives one.
    finished: bool = False  # "IBD ... finished successfully" was seen.
    # A first sync downloads headers into a temporary store, so until it is committed the node's own counts (from
    # RPC) still describe the old chain. Then the log is the only place that shows progress.
    staged: bool = False
    headers: int | None = None  # Headers downloaded so far, from the log.
    headers_total: int | None = None  # How many there will be: an estimate while it runs, exact once it is done.

    @property
    def label(self) -> str:
        return LABELS[self.step] if self.step >= 0 else "Starting"


def parse_line(line: str) -> tuple[str, str, str] | None:
    """(time, level, message), or None for a line that is not in htnd's format."""
    match = LINE.match(line.strip())
    return match.groups() if match else None


def important_lines(lines: list[str], count: int = 3) -> list[str]:
    """The lines worth showing after a failure: the last errors, else the last warnings, else the end.

    htnd ends a fatal error with a Go stack trace, which means nothing to most people.
    """
    for levels in (("CRT", "ERR"), ("WRN",)):
        picked = [line for line in lines if (parsed := parse_line(line)) and parsed[1] in levels]
        if picked:
            return picked[-count:]
    return [line for line in lines if line.strip()][-count:]


ESTIMATE_FROM_PERCENT = 5  # Below this the percentage is too coarse to estimate a total from.


def _advance(progress: Progress, step: int, percent: int | None, **changes) -> Progress:
    """Move to a step, never back to an earlier one."""
    if step < progress.step:
        return progress
    return replace(progress, step=step, percent=percent, **changes)


def update(progress: Progress, message: str) -> Progress:
    """The progress after one more log message.

    Only the messages of a sync count. At every start htnd also logs lines such as "Restored the pruning point
    UTXO set", which are not a download and must not be taken for one.

    Order seen on a real first sync: IBD started, the pruning point proof (about 2 minutes), the past pruning
    points, then headers with percentages, then the pruning point UTXO set, then blocks with percentages.
    The percentage is by DAA score, not by count, so the number of headers is only a guide to the total.
    """
    if "IBD started with peer" in message:  # A new sync starts over.
        return Progress(0, None)
    if "Starting IBD with headers proof" in message:
        return _advance(progress, 0, None, staged=True)
    if any(text in message for text in ("Downloading the pruning point proof", "Downloading the past pruning points", "Finished downloading pruning point")):
        return _advance(progress, 0, None)
    if "Downloading headers from" in message:
        return _advance(progress, 1, None)
    if match := HEADERS.search(message):
        count, percent = int(match.group(1)), int(match.group(2))
        total = count * 100 // percent if percent >= ESTIMATE_FROM_PERCENT else progress.headers_total
        return _advance(progress, 1, percent, headers=count, headers_total=total)
    if "Headers downloaded from peer" in message:
        return _advance(progress, 2, None, headers_total=progress.headers)
    if any(text in message for text in ("Checking if the suggested pruning point", "Fetching the pruning point UTXO set", "Fetched the new pruning point UTXO set")):
        return _advance(progress, 2, None)  # The balances: a step with no percentage of its own.
    if "Starting sync missing block bodies" in message:
        return _advance(progress, 3, None)
    if match := BLOCKS.search(message):
        return _advance(progress, 3, int(match.group(2)))
    if match := RESOLVING.search(message):
        return _advance(progress, 4, int(match.group(1)))
    if "finished successfully" in message and "IBD" in message:
        return replace(progress, finished=True)
    return progress
