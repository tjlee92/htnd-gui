"""Talks to a running htnd by running htnctl, never from PATH and never with a console window.

htnctl is given `-a` so a node of a different version is still answered. Its output is JSON in which 64-bit
numbers are strings, so every number is converted here.
"""

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_HIDDEN = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class CtlError(Exception):
    """A readable message, fit to show on screen."""


def _run(htnctl: Path, server: str, tail: list[str], timeout: int) -> subprocess.CompletedProcess:
    command = [str(htnctl), "-s", server, "-a", "-t", str(timeout), *tail]
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout + 5,
            creationflags=_HIDDEN,
            cwd=htnctl.parent,
            check=False,
        )
    except FileNotFoundError:
        raise CtlError("htnctl.exe was not found next to htnd.exe.") from None
    except subprocess.TimeoutExpired:
        raise CtlError("The node did not answer in time.") from None
    except OSError as error:
        raise CtlError(f"Could not run htnctl: {error.strerror}") from None


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _parse(done: subprocess.CompletedProcess) -> dict:
    text = done.stdout or ""
    start = text.find("{")
    if done.returncode != 0 or start < 0:
        message = _first_line(done.stderr or "") or _first_line(text) or "No answer from the node."
        raise CtlError(message)
    try:
        body = json.loads(text[start:])
    except ValueError:
        raise CtlError("The node's answer could not be read.") from None
    inner = next(iter(body.values())) if len(body) == 1 else body
    error = inner.get("error") if isinstance(inner, dict) else None
    if error:
        raise CtlError(error.get("message", "The node reported an error.") if isinstance(error, dict) else str(error))
    return inner


def call(htnctl: Path, server: str, command: str, *params: str, timeout: int = 10) -> dict:
    """Run one command, such as GetInfo, and return its response."""
    return _parse(_run(htnctl, server, [command, *params], timeout))


def shut_down(htnctl: Path, server: str) -> None:
    """Ask the node to stop cleanly. htnctl has no ShutDown command, so this sends the request as JSON.
    Refused by a node running with --saferpc."""
    _parse(_run(htnctl, server, ["-j", '{"shutDownRequest":{}}'], 10))


def run_text(htnctl: Path, server: str, arguments: list[str], timeout: int = 30) -> tuple[int, str]:
    """For the command box: the exit code and everything htnctl printed."""
    done = _run(htnctl, server, arguments, timeout)
    return done.returncode, ((done.stdout or "") + (done.stderr or "")).strip()


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass
class Peer:
    address: str
    outbound: bool
    version: str
    ping_ms: int
    connected_s: int
    ibd: bool


@dataclass
class PollData:
    ok: bool = False
    error: str = ""
    server_version: str = ""
    is_synced: bool = False
    is_utxo_indexed: bool = False
    is_utxo_verified: bool = False
    mempool: int = 0
    network_name: str = ""
    blocks: int = 0
    headers: int = 0
    daa_score: int = 0
    difficulty: float = 0.0
    peers: int = 0


def poll(htnctl: Path, server: str) -> PollData:
    """The numbers the Status screen shows. Raises CtlError if the node does not answer."""
    info = call(htnctl, server, "GetInfo", timeout=5)
    dag = call(htnctl, server, "GetBlockDagInfo", timeout=5)
    peers = call(htnctl, server, "GetConnectedPeerInfo", timeout=5)
    return PollData(
        ok=True,
        server_version=str(info.get("serverVersion", "")),
        is_synced=bool(info.get("isSynced")),
        is_utxo_indexed=bool(info.get("isUtxoIndexed")),
        is_utxo_verified=bool(info.get("isUtxoSetVerified")),
        mempool=_int(info.get("mempoolSize")),
        network_name=str(dag.get("networkName", "")),
        blocks=_int(dag.get("blockCount")),
        headers=_int(dag.get("headerCount")),
        daa_score=_int(dag.get("virtualDaaScore")),
        difficulty=float(dag.get("difficulty") or 0),
        peers=len(peers.get("infos") or []),
    )


def peer_list(htnctl: Path, server: str) -> list[Peer]:
    answer = call(htnctl, server, "GetConnectedPeerInfo")
    result = []
    for item in answer.get("infos") or []:
        result.append(
            Peer(
                address=str(item.get("address", "")),
                outbound=bool(item.get("isOutbound")),
                version=str(item.get("userAgent", "")),
                ping_ms=_int(item.get("lastPingDuration")) // 1_000_000,  # Nanoseconds.
                connected_s=_int(item.get("timeConnected")) // 1000,  # Milliseconds.
                ibd=bool(item.get("isIbdPeer")),
            )
        )
    return result


def banned_list(htnctl: Path, server: str) -> list[str]:
    """Banned IP addresses. htnd names the key "Addr" and gives each a port of 0, which is dropped."""
    answer = call(htnctl, server, "GetPeerAddresses")
    result = []
    for item in answer.get("bannedAddresses") or []:
        address = str(item.get("Addr") or item.get("addr") or "")
        result.append(address[:-2] if address.endswith(":0") else address)
    return sorted(address for address in result if address)


def ip_of(address: str) -> str:
    """The IP part of "1.2.3.4:42421" or "[::1]:42421". Ban and Unban take an IP, not a port."""
    if address.startswith("["):
        return address[1:].split("]")[0]
    return address.rsplit(":", 1)[0] if address.count(":") == 1 else address


@dataclass
class NetworkStats:
    network: str = ""
    hashrate: int = 0
    difficulty: float = 0.0
    daa_score: int = 0
    tips: int = 0
    mempool: int = 0
    pruning_point: str = ""
    circulating_htn: float | None = None  # None when the node has no UTXO index.
    max_htn: float | None = None
    utxo_verified: bool = False
    utxo_indexed: bool = False


def network_stats(htnctl: Path, server: str) -> NetworkStats:
    dag = call(htnctl, server, "GetBlockDagInfo")
    info = call(htnctl, server, "GetInfo")
    hashes = call(htnctl, server, "EstimateNetworkHashesPerSecond", "1000", "-")
    stats = NetworkStats(
        network=str(dag.get("networkName", "")),
        hashrate=_int(hashes.get("networkHashesPerSecond")),
        difficulty=float(dag.get("difficulty") or 0),
        daa_score=_int(dag.get("virtualDaaScore")),
        tips=len(dag.get("tipHashes") or []),
        mempool=_int(info.get("mempoolSize")),
        pruning_point=str(dag.get("pruningPointHash", "")),
        utxo_verified=bool(info.get("isUtxoSetVerified")),
        utxo_indexed=bool(info.get("isUtxoIndexed")),
    )
    if stats.utxo_indexed:  # GetCoinSupply needs the index.
        try:
            coin = call(htnctl, server, "GetCoinSupply")
            stats.circulating_htn = _int(coin.get("circulatingSompi")) / 1e8
            stats.max_htn = _int(coin.get("maxSompi")) / 1e8
        except CtlError:
            pass
    return stats


def hashrate_text(value: float) -> str:
    for unit in ("H/s", "kH/s", "MH/s", "GH/s", "TH/s", "PH/s", "EH/s"):
        if value < 1000:
            return f"{value:.1f} {unit}" if unit != "H/s" else f"{value:.0f} {unit}"
        value /= 1000
    return f"{value:.1f} ZH/s"
