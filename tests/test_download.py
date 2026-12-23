import hashlib
import io
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from htnd_gui import download
from htnd_gui.download import DownloadError, Release


def make_zip(names=("HTND-v2.19.3/htnd.exe", "HTND-v2.19.3/htnctl.exe", "HTND-v2.19.3/genkeypair.exe")) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, b"MZ fake " + name.encode())
    return buffer.getvalue()


@pytest.fixture
def server():
    payload = make_zip()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/x.zip", payload
    httpd.shutdown()


def release(url, payload, sha=None):
    return Release("v1", "x.zip", url, len(payload), sha or hashlib.sha256(payload).hexdigest())


def test_download_checks_and_keeps_file(server, tmp_path):
    url, payload = server
    seen = []
    download.download(release(url, payload), tmp_path / "x.zip", lambda d, t: seen.append((d, t)))
    assert (tmp_path / "x.zip").read_bytes() == payload
    assert seen[-1] == (len(payload), len(payload))
    assert not list(tmp_path.glob("*.part"))


def test_wrong_checksum_leaves_nothing(server, tmp_path):
    url, payload = server
    with pytest.raises(DownloadError, match="checksum"):
        download.download(release(url, payload, sha="0" * 64), tmp_path / "x.zip")
    assert not (tmp_path / "x.zip").exists() and not list(tmp_path.glob("*.part"))


def test_cancel_leaves_nothing(server, tmp_path):
    url, payload = server
    with pytest.raises(DownloadError, match="cancelled"):
        download.download(release(url, payload), tmp_path / "x.zip", cancelled=lambda: True)
    assert not (tmp_path / "x.zip").exists() and not list(tmp_path.glob("*.part"))


def test_install_takes_every_program_in_the_zip(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip(("HTND-v2.19.3/HTND.exe", "HTND-v2.19.3/htnctl.exe", "HTND-v2.19.3/htnwallet.exe", "readme.txt")))
    hashes = download.install(archive, tmp_path / "bin")
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == ["htnctl.exe", "htnd.exe", "htnwallet.exe", "readme.txt"]
    assert sorted(hashes) == ["htnctl.exe", "htnd.exe", "htnwallet.exe", "readme.txt"]


def test_install_refuses_a_zip_that_would_overwrite_the_app_or_repeats_a_name(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip(("htnd.exe", "htnctl.exe", "HTND-gui.exe")))
    with pytest.raises(DownloadError, match="cannot be installed"):
        download.install(archive, tmp_path / "bin")
    archive.write_bytes(make_zip(("a/htnd.exe", "b/htnd.exe", "htnctl.exe")))
    with pytest.raises(DownloadError, match="more than once"):
        download.install(archive, tmp_path / "bin2")
    assert not (tmp_path / "bin").exists() or not any((tmp_path / "bin").iterdir())


def test_install_finds_upper_case_names_and_rejects_missing(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip(("HTND.exe", "HTNCTL.EXE")))
    download.install(archive, tmp_path / "bin")
    assert (tmp_path / "bin" / "htnd.exe").is_file()
    archive.write_bytes(make_zip(("htnd.exe",)))
    with pytest.raises(DownloadError, match="htnctl.exe"):
        download.install(archive, tmp_path / "bin2")


def test_install_rejects_a_non_zip(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"not a zip")
    with pytest.raises(DownloadError, match="not a valid zip"):
        download.install(tmp_path / "a.zip", tmp_path / "bin")


def test_pick_asset():
    data = {"tag_name": "v2.19.3", "assets": [
        {"name": "HTND-v2.19.3-linux-amd64.tar.gz", "digest": "sha256:aa"},
        {"name": "HTND-v2.19.3-windows-amd64.zip", "digest": "sha256:ABCD", "size": 5, "browser_download_url": "https://x/y.zip"}]}
    picked = download.pick_asset(data)
    assert (picked.tag, picked.name, picked.sha256, picked.size) == ("v2.19.3", "HTND-v2.19.3-windows-amd64.zip", "abcd", 5)
    with pytest.raises(DownloadError, match="checksum"):
        download.pick_asset({"assets": [{"name": "a-windows-amd64.zip"}]})
    with pytest.raises(DownloadError, match="no Windows"):
        download.pick_asset({"assets": []})


def test_install_changes_nothing_if_one_program_cannot_be_replaced(tmp_path):
    import os
    import stat

    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "htnd.exe").write_bytes(b"old htnd")
    (folder / "genkeypair.exe").write_bytes(b"locked")
    os.chmod(folder / "genkeypair.exe", stat.S_IREAD)  # Stands in for a program that is running.
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip())
    try:
        with pytest.raises(DownloadError, match="genkeypair.exe is in use"):
            download.install(archive, folder)
    finally:
        os.chmod(folder / "genkeypair.exe", stat.S_IWRITE | stat.S_IREAD)
    assert (folder / "htnd.exe").read_bytes() == b"old htnd"
    assert sorted(p.name for p in folder.iterdir()) == ["genkeypair.exe", "htnd.exe"]
