import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.fixture
def server():
    """Makes fake Quick sync servers, and closes them afterwards."""
    from fake_quicksync import Server

    made = []

    def make(payload: bytes) -> "Server":
        made.append(Server(payload))
        return made[-1]

    yield make
    for item in made:
        item.http.shutdown()
        item.http.server_close()
