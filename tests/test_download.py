import hashlib
import io
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from htnd_gui import download, system
from htnd_gui.system import EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.download import DownloadError, Release


def make_zip(names=(f"HTND-v2.19.3/htnd{EXE}", f"HTND-v2.19.3/htnctl{EXE}", f"HTND-v2.19.3/genkeypair{EXE}")) -> bytes:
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
    archive.write_bytes(make_zip((f"HTND-v2.19.3/HTND{EXE}", f"HTND-v2.19.3/htnctl{EXE}", f"HTND-v2.19.3/htnwallet{EXE}", "readme.txt")))
    hashes = download.install(archive, tmp_path / "bin")
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == [f"htnctl{EXE}", f"htnd{EXE}", f"htnwallet{EXE}", "readme.txt"]
    assert sorted(hashes) == [f"htnctl{EXE}", f"htnd{EXE}", f"htnwallet{EXE}", "readme.txt"]


def test_install_refuses_a_zip_that_would_overwrite_the_app_or_repeats_a_name(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip((f"htnd{EXE}", f"htnctl{EXE}", "HTND-gui.exe")))
    with pytest.raises(DownloadError, match="cannot be installed"):
        download.install(archive, tmp_path / "bin")
    archive.write_bytes(make_zip((f"a/htnd{EXE}", f"b/htnd{EXE}", f"htnctl{EXE}")))
    with pytest.raises(DownloadError, match="more than once"):
        download.install(archive, tmp_path / "bin2")
    assert not (tmp_path / "bin").exists() or not any((tmp_path / "bin").iterdir())


def test_install_finds_upper_case_names_and_rejects_missing(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip((f"HTND{EXE}", f"HTNCTL{EXE}")))
    download.install(archive, tmp_path / "bin")
    assert (tmp_path / "bin" / f"htnd{EXE}").is_file()
    archive.write_bytes(make_zip((f"htnd{EXE}",)))
    with pytest.raises(DownloadError, match=f"htnctl{EXE}"):
        download.install(archive, tmp_path / "bin2")


def test_install_rejects_a_non_zip(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"not a zip")
    with pytest.raises(DownloadError, match="not a valid zip"):
        download.install(tmp_path / "a.zip", tmp_path / "bin")


ALL_FILES = [
    {"name": "HTND-v2.19.3-linux-aarch64.zip", "digest": "sha256:AA", "size": 3, "browser_download_url": "https://x/arm.zip"},
    {"name": "HTND-v2.19.3-linux-amd64.zip", "digest": "sha256:BB", "size": 4, "browser_download_url": "https://x/linux.zip"},
    {"name": "HTND-v2.19.3-windows-amd64.zip", "digest": "sha256:ABCD", "size": 5, "browser_download_url": "https://x/y.zip"},
    {"name": "HTND-v2.19.3-linux-amd64.tar.gz", "digest": "sha256:CC"}]


@pytest.mark.parametrize("system_name, machine, expected", [
    ("windows", "AMD64", "HTND-v2.19.3-windows-amd64.zip"),
    ("linux", "x86_64", "HTND-v2.19.3-linux-amd64.zip"),
    ("linux", "aarch64", "HTND-v2.19.3-linux-aarch64.zip"),
    ("linux", "arm64", "HTND-v2.19.3-linux-aarch64.zip")])
def test_pick_asset_takes_this_systems_file(monkeypatch, system_name, machine, expected):
    monkeypatch.setattr(system, "IS_WINDOWS", system_name == "windows")
    monkeypatch.setattr(system.platform, "machine", lambda: machine)
    picked = download.pick_asset({"tag_name": "v2.19.3", "assets": ALL_FILES})
    assert (picked.tag, picked.name) == ("v2.19.3", expected)
    with pytest.raises(DownloadError, match="checksum"):
        download.pick_asset({"assets": [{"name": expected}]})
    with pytest.raises(DownloadError, match="no download for"):
        download.pick_asset({"assets": []})


def test_pick_asset_has_no_file_for_a_processor_without_a_release(monkeypatch):
    monkeypatch.setattr(system, "IS_WINDOWS", False)
    monkeypatch.setattr(system.platform, "machine", lambda: "riscv64")
    with pytest.raises(DownloadError, match="no download for"):
        download.pick_asset({"assets": ALL_FILES})


def test_install_changes_nothing_if_one_program_cannot_be_replaced(tmp_path):
    import os
    import stat

    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / f"htnd{EXE}").write_bytes(b"old htnd")
    (folder / f"genkeypair{EXE}").write_bytes(b"locked")
    os.chmod(folder / f"genkeypair{EXE}", stat.S_IREAD)  # Stands in for a program that is running.
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip())
    try:
        with pytest.raises(DownloadError, match=f"genkeypair{EXE} is in use"):
            download.install(archive, folder)
    finally:
        os.chmod(folder / f"genkeypair{EXE}", stat.S_IWRITE | stat.S_IREAD)
    assert (folder / f"htnd{EXE}").read_bytes() == b"old htnd"
    assert sorted(p.name for p in folder.iterdir()) == [f"genkeypair{EXE}", f"htnd{EXE}"]
