"""A stand-in for the Quick sync server, on this PC."""

import hashlib
import io
import json
import os
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from htnd_gui import quicksync

PREFIX = "datadir/hoosat-mainnet/datadir2/"


def make_archive(files: dict[str, bytes], extra: list[tarfile.TarInfo] | None = None) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
        for info in extra or []:
            archive.addfile(info)
    return out.getvalue()


def good_archive(marker: bytes = b"new") -> bytes:
    return make_archive(
        {
            PREFIX + "version": b"1",
            PREFIX + "CURRENT": marker,
            PREFIX + "sub/000001.sst": os.urandom(300_000),
            "datadir/hoosat-mainnet/peers.json": b"not wanted",
            "datadir/htnd.conf": b"not wanted",
        }
    )


class Server:
    """Serves metadata.json and archive.tar.gz. `payloads` is what each download gets in turn (the last one stays)."""

    def __init__(self, payload: bytes) -> None:
        self.payloads = [payload]
        self.described = payload  # What metadata.json describes.
        self.downloads = 0
        self.sha = None  # Set to publish a wrong one.
        self.pause: threading.Event | None = None  # Set to send half the file, then wait for it.
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, body: bytes, with_body: bool, pause: threading.Event | None = None) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if with_body:
                    try:
                        if pause:
                            self.wfile.write(body[: len(body) // 2])
                            self.wfile.flush()
                            pause.wait(20)
                            body = body[len(body) // 2 :]
                        self.wfile.write(body)
                    except OSError:
                        pass  # The other side stopped reading.

            def do_HEAD(self) -> None:
                self._send(owner.described, False)

            def do_GET(self) -> None:
                if self.path == "/metadata.json":
                    body = {
                        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400)),  # Made yesterday: older than "3 days old" data is not.
                        "size_bytes": len(owner.described),
                        "sha256": owner.sha or hashlib.sha256(owner.described).hexdigest(),
                    }
                    self._send(json.dumps(body).encode(), True)
                    return
                payload = owner.payloads[min(owner.downloads, len(owner.payloads) - 1)]
                owner.downloads += 1
                owner.described = payload if len(owner.payloads) > 1 else owner.described
                self._send(payload, True, owner.pause)

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self.http.server_port}"
        self.source = quicksync.Source(url + "/metadata.json", url + "/archive.tar.gz")
