"""Turns the settings into htnd's command line, and works out where its RPC and logs are.

The user's launch parameters are written as they would be after htnd on a command line. The app always
adds --appdir, the network flag and --utxoindex itself. If the user gives --appdir too, theirs is used.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from htnd_gui import paths, system
from htnd_gui.settings import DEFAULT_PEERS, Settings


@dataclass(frozen=True)
class Network:
    name: str  # htnd adds this to --appdir.
    flag: str | None
    p2p_port: int
    rpc_port: int


NETWORKS = {
    "mainnet": Network("hoosat-mainnet", None, 42421, 42420),
    "testnet": Network("hoosat-testnet", "--testnet", 42423, 42422),
    "devnet": Network("hoosat-devnet", "--devnet", 42427, 42426),
}


def network(settings: Settings) -> Network:
    return NETWORKS.get(settings.network, NETWORKS["mainnet"])


# ---- reading the user's launch parameters ----

def split_arguments(text: str) -> list[str]:
    """Splits a command line the way Windows does: on spaces outside double quotes, which are then removed.
    Backslashes are ordinary characters, so paths can be written as they are. Raises ValueError for an
    unclosed quotation mark."""
    tokens: list[str] = []
    current: list[str] = []
    quoted = started = False
    for character in text:
        if character == '"':
            quoted = not quoted
            started = True
        elif character.isspace() and not quoted:
            if started or current:
                tokens.append("".join(current))
                current, started = [], False
        else:
            current.append(character)
    if quoted:
        raise ValueError("unclosed quotation mark")
    if started or current:
        tokens.append("".join(current))
    return tokens


def parse_problem(text: str) -> str:
    """Why the launch parameters cannot be read, or an empty string if they can."""
    try:
        split_arguments(text)
    except ValueError:
        return "A quotation mark is not closed."
    return ""


def extra_list(settings: Settings) -> list[str]:
    """The user's launch parameters as separate arguments, without the quotation marks around values."""
    try:
        return split_arguments(settings.extra_args)
    except ValueError:
        return []


def option_count(settings: Settings) -> int:
    """How many options the user has set, for the "3 set" next to the link. The default peers are not counted."""
    return sum(1 for token in _without_default_peers(extra_list(settings)) if token.startswith("-"))


def has_flag(arguments: list[str], name: str) -> bool:
    return any(token == f"--{name}" or token.startswith(f"--{name}=") for token in arguments)


def _option(arguments: list[str], name: str, short: str = "") -> str | None:
    """The value of `--name=value`, `--name value`, `-s value` or `-svalue`, as the last one given."""
    found = None
    for position, argument in enumerate(arguments):
        if argument.startswith(f"--{name}="):
            found = argument.split("=", 1)[1]
        elif argument == f"--{name}" and position + 1 < len(arguments):
            found = arguments[position + 1]
        elif short and argument == f"-{short}" and position + 1 < len(arguments):
            found = arguments[position + 1]
        elif short and argument.startswith(f"-{short}") and not argument.startswith("--") and len(argument) > 2:
            found = argument[2:]
    return found


def _without_option(arguments: list[str], name: str, short: str = "") -> list[str]:
    """The arguments with every `--name` (or `-s`) and its value taken out."""
    kept, skip = [], False
    for argument in arguments:
        if skip:
            skip = False
            continue
        if argument == f"--{name}" or (short and argument == f"-{short}"):
            skip = True
        elif argument.startswith(f"--{name}=") or (short and argument.startswith(f"-{short}") and not argument.startswith("--") and len(argument) > 2):
            continue
        else:
            kept.append(argument)
    return kept


def _without_default_peers(arguments: list[str]) -> list[str]:
    """The arguments without `-a <peer>` (or `--addpeer`) for the default peers. Peers the user added stay."""
    kept = []
    position = 0
    while position < len(arguments):
        argument = arguments[position]
        value, used = None, 1
        if argument in ("-a", "--addpeer") and position + 1 < len(arguments):
            value, used = arguments[position + 1], 2
        elif argument.startswith("--addpeer="):
            value = argument.split("=", 1)[1]
        elif argument.startswith("-a") and not argument.startswith("--") and len(argument) > 2:
            value = argument[2:]
        if value in DEFAULT_PEERS:
            position += used
        else:
            kept.append(argument)
            position += 1
    return kept


# ---- the command line ----

def data_dir(settings: Settings) -> Path:
    """Where htnd keeps its data: --appdir from the launch parameters if given, else the Data folder setting.

    A relative --appdir is taken relative to the app's own folder, because htnd itself would otherwise resolve
    it against wherever the app happened to start it.
    """
    given = _option(extra_list(settings), "appdir", "b")
    if not given:
        return settings.data_folder()
    path = Path(given)
    return path if path.is_absolute() else (paths.home() / path).resolve()


def appdir_overridden(settings: Settings) -> bool:
    return _option(extra_list(settings), "appdir", "b") is not None


def locked_args(settings: Settings) -> list[str]:
    """What the app always adds."""
    net = network(settings)
    args = [f"--appdir={data_dir(settings)}"]
    if net.flag:
        args.append(net.flag)
    args.append("--utxoindex")  # Always: wallets need it, and a Quick sync copy contains the index.
    return args


def build_args(settings: Settings) -> list[str]:
    extra = _without_option(extra_list(settings), "appdir", "b")
    extra = [a for a in extra if a != "--utxoindex" and not a.startswith("--utxoindex=")]  # Already added above.
    if network(settings).flag or has_flag(extra, "connect"):
        # The default peers are mainnet's, and htnd refuses to start with both --addpeer and --connect.
        extra = _without_default_peers(extra)
    return locked_args(settings) + extra


def without_reset_db(arguments: list[str]) -> list[str]:
    return [a for a in arguments if a != "--reset-db" and not a.startswith("--reset-db=")]


def command_preview(settings: Settings) -> str:
    """The command as it would be typed, for the launch parameters dialog."""
    return system.HTND + " " + subprocess.list2cmdline(build_args(settings))


def memory_env(settings: Settings) -> dict[str, str]:
    """Environment variables for htnd. Its own default stays unless the user set a memory limit.

    GOMEMLIMIT is the Go runtime's soft limit: it collects garbage harder as it nears the limit, but can still go
    over it. It is read when htnd starts, so a change applies from the next start.
    """
    if settings.memory_limit_gb <= 0:
        return {}
    return {"GOMEMLIMIT": f"{int(settings.memory_limit_gb * 1024)}MiB"}


# ---- where the node can be reached ----

def _loopback(address: str, default_port: int) -> str:
    host, _, port = address.rpartition(":")
    if not port.isdigit():
        host, port = address, str(default_port)  # A bare host, such as 0.0.0.0, uses the default port.
    host = host.strip("[]")
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"  # The node listens on every interface, but the app talks to it from this PC.
    return f"{host}:{port}"


def rpc_address(settings: Settings) -> str:
    """Where htnctl should connect. A --rpclisten in the launch parameters wins."""
    net = network(settings)
    given = _option(extra_list(settings), "rpclisten")
    return _loopback(given, net.rpc_port) if given else f"127.0.0.1:{net.rpc_port}"


def rpc_is_exposed(settings: Settings) -> bool:
    """True if the launch parameters make RPC listen beyond this PC. RPC has no password."""
    given = _option(extra_list(settings), "rpclisten")
    if not given:
        return False
    host = given.rpartition(":")[0] if given.rpartition(":")[2].isdigit() else given
    return host.strip("[]") not in ("127.0.0.1", "localhost", "::1")


def p2p_port(settings: Settings) -> int:
    net = network(settings)
    given = _option(extra_list(settings), "listen")
    if given:
        port = given.rpartition(":")[2]
        if port.isdigit():
            return int(port)
    return net.p2p_port


def log_folder(settings: Settings) -> Path:
    return data_dir(settings) / network(settings).name / "logs"


PORT_IN_USE = re.compile(r"address already in use|only one usage of each socket address", re.IGNORECASE)
LISTEN_PORT = re.compile(r"listen tcp\d?\s+\S*?:(\d+):")


def port_conflict(lines: list[str]) -> int | None:
    """None if htnd did not fail because a port was taken. Otherwise the port, or 0 if it can't be told.

    htnd prints the failure well above the end of its output, followed by a stack trace, so all lines
    must be searched. Real message, from htnd 2.19.3 on Windows:
    "Exiting: Error starting the net adapter: listen tcp 127.0.0.1:52421: bind: Only one usage of
    each socket address (protocol/network address/port) is normally permitted."
    """
    for line in lines:
        if PORT_IN_USE.search(line):
            found = LISTEN_PORT.search(line)
            return int(found.group(1)) if found else 0
    return None
