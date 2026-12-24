import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from htnd_gui import logparse, nodeargs, paths, settings
from htnd_gui.system import DATA_FOLDER, EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.restart import RestartPolicy


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HTND_GUI_HOME", str(tmp_path))
    return tmp_path


# ---- paths and settings ----

def test_default_data_folder_is_next_to_the_exe(isolated_home):
    assert paths.default_data_dir() == isolated_home / DATA_FOLDER
    assert settings.Settings().data_folder() == isolated_home / DATA_FOLDER


def test_source_run_never_uses_a_real_folder(monkeypatch):
    monkeypatch.delenv("HTND_GUI_HOME")
    assert paths.home().name == "dev-home"


def test_settings_round_trip_and_ignore_junk(isolated_home):
    s = settings.Settings(network="testnet", auto_restart=False, extra_args="--maxinpeers=64")
    settings.save(s)
    assert settings.load() == s
    paths.settings_file().write_text(json.dumps({"network": 5, "utxo_index": False, "nope": 1}), encoding="utf-8")
    loaded = settings.load()
    assert loaded.network == "mainnet"  # Wrong type: default kept.
    assert not hasattr(loaded, "utxo_index")  # The old switch is gone; an old file that has it still loads.


def test_settings_file_with_a_byte_order_mark(isolated_home):
    paths.settings_file().write_bytes(b"\xef\xbb\xbf" + json.dumps({"network": "testnet"}).encode())
    assert settings.load().network == "testnet"


def test_opening_the_app_does_not_start_the_node_by_default(isolated_home):
    assert settings.Settings().start_on_launch is False
    assert settings.load().start_on_launch is False  # No file at all.


def test_old_settings_that_started_the_node_are_switched_off_once(isolated_home):
    paths.settings_file().write_text(json.dumps({"start_on_launch": True, "network": "testnet", "setup_done": True}), encoding="utf-8")
    loaded = settings.load()
    assert loaded.start_on_launch is False and loaded.network == "testnet" and loaded.setup_done  # Only that one is changed.
    settings.save(loaded)
    loaded.start_on_launch = True  # The user turns it on in Settings on purpose.
    settings.save(loaded)
    assert settings.load().start_on_launch is True  # And it now stays on.


def test_broken_settings_file_gives_defaults(isolated_home):
    paths.settings_file().write_text("{not json", encoding="utf-8")
    assert settings.load() == settings.Settings(extra_args=settings.DEFAULT_ARGS)


def test_a_new_install_starts_with_the_default_peers(isolated_home):
    s = settings.load()  # No file yet.
    assert s.extra_args == settings.DEFAULT_ARGS and s.extra_args.count("-a ") == 6
    args = nodeargs.build_args(s)
    assert args[:2] == [f"--appdir={isolated_home / DATA_FOLDER}", "--utxoindex"]
    assert args[2:] == [part for peer in settings.DEFAULT_PEERS for part in ("-a", peer)]
    assert nodeargs.option_count(s) == 0  # They are not counted as options the user set.


def test_old_empty_launch_parameters_get_the_default_peers_once(isolated_home):
    paths.settings_file().write_text(json.dumps({"version": 2, "extra_args": "", "setup_done": True}), encoding="utf-8")
    loaded = settings.load()
    assert loaded.extra_args == settings.DEFAULT_ARGS and loaded.setup_done and loaded.version == 3
    loaded.extra_args = ""  # The user removes them on purpose.
    settings.save(loaded)
    assert settings.load().extra_args == ""  # And they stay removed.


def test_old_launch_parameters_the_user_wrote_are_left_alone(isolated_home):
    paths.settings_file().write_text(json.dumps({"version": 2, "extra_args": "--maxinpeers=64"}), encoding="utf-8")
    assert settings.load().extra_args == "--maxinpeers=64"


def test_the_default_peers_are_left_out_off_mainnet_and_with_connect(isolated_home):
    mine = "-a 203.0.113.5:42421"
    testnet = nodeargs.build_args(settings.Settings(network="testnet", extra_args=f"{settings.DEFAULT_ARGS} {mine}"))
    assert testnet[-2:] == ["-a", "203.0.113.5:42421"] and testnet.count("-a") == 1  # Only the user's own stays.
    connect = nodeargs.build_args(settings.Settings(extra_args=f"{settings.DEFAULT_ARGS} --connect=203.0.113.9:42421"))
    assert "-a" not in connect and connect[-1] == "--connect=203.0.113.9:42421"
    a, b, c = settings.DEFAULT_PEERS[:3]
    forms = nodeargs.build_args(settings.Settings(network="testnet", extra_args=f"-a{a} --addpeer {b} --addpeer={c} {mine}"))
    assert forms[-2:] == ["-a", "203.0.113.5:42421"] and len(forms) == 5  # --appdir, --testnet and --utxoindex are the others.
    kept = nodeargs.build_args(settings.Settings(extra_args=f"-a {a} {mine}"))  # Mainnet, no --connect: nothing is dropped.
    assert kept[2:] == ["-a", a, "-a", "203.0.113.5:42421"]
    assert nodeargs.option_count(settings.Settings(extra_args=f"{settings.DEFAULT_ARGS} {mine}")) == 1


def test_htnctl_sits_beside_htnd():
    s = settings.Settings()
    assert s.htnctl_exe() == s.htnd_exe().with_name(f"htnctl{EXE}")


# ---- command line ----

def test_args_for_mainnet_default(isolated_home):
    args = nodeargs.build_args(settings.Settings())
    assert args == [f"--appdir={isolated_home / DATA_FOLDER}", "--utxoindex"]


def test_args_testnet_with_extra_always_has_utxo_index(isolated_home):
    args = nodeargs.build_args(settings.Settings(network="testnet", extra_args="--maxinpeers=64 --nodnsseed"))
    assert "--testnet" in args and args.count("--utxoindex") == 1
    assert args[-2:] == ["--maxinpeers=64", "--nodnsseed"]


def test_a_typed_utxoindex_is_not_doubled(isolated_home):
    args = nodeargs.build_args(settings.Settings(extra_args="--utxoindex --maxinpeers=64 --utxoindex=false"))
    assert args.count("--utxoindex") == 1 and not any(a.startswith("--utxoindex=") for a in args)
    assert "--maxinpeers=64" in args


def test_bare_rpclisten_host_uses_the_default_port():
    assert nodeargs.rpc_address(settings.Settings(extra_args="--rpclisten=0.0.0.0")) == "127.0.0.1:42420"
    assert nodeargs.rpc_address(settings.Settings(network="testnet", extra_args="--rpclisten=192.168.1.5")) == "192.168.1.5:42422"


def test_users_own_example_command_line(isolated_home):
    s = settings.Settings(extra_args="-a 203.0.113.5:42421 --saferpc --rpclisten=0.0.0.0")
    assert nodeargs.build_args(s) == [f"--appdir={isolated_home / DATA_FOLDER}", "--utxoindex", "-a", "203.0.113.5:42421", "--saferpc", "--rpclisten=0.0.0.0"]
    assert nodeargs.option_count(s) == 3
    assert nodeargs.has_flag(nodeargs.extra_list(s), "saferpc")
    assert nodeargs.rpc_is_exposed(s)
    assert not nodeargs.rpc_is_exposed(settings.Settings(extra_args="--rpclisten=127.0.0.1:42420"))
    assert not nodeargs.rpc_is_exposed(settings.Settings())


def test_appdir_in_launch_parameters_overrides_the_data_folder(isolated_home):
    s = settings.Settings(extra_args='--appdir=htnd2 --maxinpeers=8')
    assert nodeargs.data_dir(s) == (isolated_home / "htnd2").resolve()  # Relative to the app's folder.
    args = nodeargs.build_args(s)
    assert args.count(f"--appdir={(isolated_home / 'htnd2').resolve()}") == 1 and "--appdir=htnd2" not in args
    assert nodeargs.log_folder(s) == (isolated_home / "htnd2").resolve() / "hoosat-mainnet" / "logs"
    if sys.platform == "win32":
        assert nodeargs.data_dir(settings.Settings(extra_args=r"-b C:\data\node")) == Path(r"C:\data\node")
        assert nodeargs.data_dir(settings.Settings(extra_args=r'--appdir "C:\my folder\htnd"')) == Path(r"C:\my folder\htnd")
    else:
        assert nodeargs.data_dir(settings.Settings(extra_args="-b /data/node")) == Path("/data/node")
        assert nodeargs.data_dir(settings.Settings(extra_args='--appdir "/my folder/htnd"')) == Path("/my folder/htnd")
    assert nodeargs.appdir_overridden(s) and not nodeargs.appdir_overridden(settings.Settings())


def test_quotes_are_removed_and_unclosed_quotes_reported():
    assert nodeargs.extra_list(settings.Settings(extra_args='--uacomment="my node"')) == ["--uacomment=my node"]
    assert nodeargs.parse_problem('--uacomment="oops') != "" and nodeargs.parse_problem("--saferpc") == ""


def test_command_preview():
    assert nodeargs.command_preview(settings.Settings(extra_args="--saferpc")).startswith(f"htnd{EXE} --appdir=")
    assert nodeargs.command_preview(settings.Settings(extra_args="--saferpc")).endswith("--utxoindex --saferpc")


def test_rpc_address_default_and_override():
    assert nodeargs.rpc_address(settings.Settings()) == "127.0.0.1:42420"
    assert nodeargs.rpc_address(settings.Settings(network="testnet")) == "127.0.0.1:42422"
    assert nodeargs.rpc_address(settings.Settings(extra_args="--rpclisten=127.0.0.1:50000")) == "127.0.0.1:50000"
    assert nodeargs.rpc_address(settings.Settings(extra_args="--rpclisten :50001")) == "127.0.0.1:50001"
    assert nodeargs.rpc_address(settings.Settings(extra_args="--rpclisten=0.0.0.0:50002")) == "127.0.0.1:50002"


def test_p2p_port_default_and_override():
    assert nodeargs.p2p_port(settings.Settings()) == 42421
    assert nodeargs.p2p_port(settings.Settings(extra_args="--listen=0.0.0.0:50003")) == 50003


def test_log_folder_includes_network_name(isolated_home):
    assert nodeargs.log_folder(settings.Settings()) == isolated_home / DATA_FOLDER / "hoosat-mainnet" / "logs"


def test_port_conflict_from_the_real_message():
    real = ("2026-12-18 10:57:21.353 [CRT] HSATD: Exiting: Error starting the net adapter: listen tcp 127.0.0.1:52421: bind: "
            "Only one usage of each socket address (protocol/network address/port) is normally permitted.")
    stack = ["P2P error listening on 127.0.0.1:52421", "github.com/x/y.(*z).listenOn", "\tgithub.com/x/y/app.go:166"] * 8
    assert nodeargs.port_conflict(["x", real, *stack]) == 52421  # Found though far from the end.
    assert nodeargs.port_conflict(["listen tcp :42421: bind: address already in use"]) == 42421
    assert nodeargs.port_conflict(["something: address already in use"]) == 0  # Port unknown.
    assert nodeargs.port_conflict(["Accepted block abc"]) is None


def test_important_lines_skip_the_stack_trace():
    lines = [
        "2026-12-18 10:00:00.000 [INF] HSATD: starting",
        "2026-12-18 10:00:01.000 [WRN] ADXR: Can't listen on 127.0.0.1:1",
        "2026-12-18 10:00:01.100 [CRT] HSATD: Exiting: Error starting the net adapter",
        "P2P error listening on 127.0.0.1:1",
        "\tgithub.com/x/y.go:12",
    ]
    assert logparse.important_lines(lines) == [lines[2]]
    assert logparse.important_lines(lines[:2]) == [lines[1]]
    assert logparse.important_lines(["a", "b"]) == ["a", "b"]


# ---- log parsing ----

def test_parse_line():
    assert logparse.parse_line("2026-12-18 14:22:07.123 [INF] PROT: hello") == ("2026-12-18 14:22:07.123", "INF", "PROT: hello")
    assert logparse.parse_line("not a log line") is None


def test_progress_follows_the_order_seen_on_a_real_first_sync():
    """The lines are from a real mainnet node's log (htnd 2.19.3), in the order they appeared."""
    p = logparse.Progress()
    for message, expected in [
        ("PROT: IBD started with peer <0d15: 189.72.146.62:42421> and relayBlockHash f9c0", (0, None)),
        ("PROT: Starting IBD with headers proof", (0, None)),
        ("PROT: Downloading the pruning point proof from <0d15: 189.72.146.62:42421>", (0, None)),
        ("PROT: Downloading the past pruning points and the pruning point anticone from <52af: 104.234.167.214:42421>", (0, None)),
        ("PROT: Finished downloading pruning point and its anticone from <52af>. Total blocks downloaded: 7", (0, None)),
        ("PROT: Downloading headers from <52af: 104.234.167.214:42421>", (1, None)),
        ("PROT: IBD: Processed 4097 block headers (1%)", (1, 1)),
        ("PROT: IBD: Processed 800000 block headers (40%)", (1, 40)),
        ("PROT: Headers downloaded from peer <52af>", (2, None)),
        ("PROT: Checking if the suggested pruning point abc is compatible to the node DAG", (2, None)),
        ("PROT: Fetching the pruning point UTXO set", (2, None)),
        ("PROT: Fetched the new pruning point UTXO set", (2, None)),
        ("PROT: Starting sync missing block bodies", (3, None)),
        ("PROT: IBD: Processed 1284100 blocks (63%)", (3, 63)),
        ("BDAG: Resolving virtual. Estimated progress: 40%", (4, 40)),
    ]:
        p = logparse.update(p, message)
        assert (p.step, p.percent) == expected, message
    p = logparse.update(p, "PROT: IBD with peer 1.2.3.4 finished successfully")
    assert p.finished and p.step == 4


def test_headers_downloading_is_never_shown_as_balances():
    """The reported bug: header progress after the past pruning points was ignored, leaving 'Getting balances'."""
    p = logparse.Progress()
    for message in ("PROT: Downloading the past pruning points and the pruning point anticone from x", "PROT: Downloading headers from x",
                    "PROT: IBD: Processed 4097 block headers (1%)"):
        p = logparse.update(p, message)
    assert p.label == "Downloading headers" and p.percent == 1


def test_steps_never_go_backwards():
    p = logparse.Progress(3, 50)
    assert logparse.update(p, "PROT: IBD: Processed 9 block headers (99%)") == p
    assert logparse.update(p, "PROT: Downloading the pruning point proof from x") == p
    assert logparse.update(p, "PROT: IBD started with peer x and relayBlockHash y").step == 0  # A new sync starts over.


def test_startup_pruning_lines_are_not_a_download():
    p = logparse.Progress()
    for line in ("PRNM: Restoring the pruning point UTXO set from acceptance data",
                 "PRNM: Restored the pruning point UTXO set (diff method: acceptance-data)",
                 "PRNM: Updating the pruning point UTXO set"):
        assert logparse.update(p, line) == p


def test_unrelated_lines_change_nothing():
    p = logparse.Progress(2, 50)
    assert logparse.update(p, "PROT: Accepted block 7f3a via relay") == p


# ---- restart policy ----

class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def test_restart_delays_grow_then_give_up():
    clock = Clock()
    policy = RestartPolicy(delays=(10, 30, 60), clock=clock)
    policy.node_started()
    assert [policy.next_delay() for _ in range(4)] == [10, 30, 60, None]


def test_running_long_enough_resets_the_count():
    clock = Clock()
    policy = RestartPolicy(delays=(10, 30), stable_after=600, clock=clock)
    policy.node_started()
    assert policy.next_delay() == 10
    policy.node_started()
    clock.now += 601
    assert policy.next_delay() == 10  # Fresh set of tries.


def test_short_runs_do_not_reset():
    clock = Clock()
    policy = RestartPolicy(delays=(10, 30), stable_after=600, clock=clock)
    for expected in (10, 30, None):
        policy.node_started()
        clock.now += 5
        assert policy.next_delay() == expected


def test_user_start_clears_the_record():
    policy = RestartPolicy(delays=(10,), clock=Clock())
    policy.node_started()
    assert policy.next_delay() == 10 and policy.next_delay() is None
    policy.user_started()
    assert policy.next_delay() == 10


def test_port_owner_is_found_and_checked_before_ending(monkeypatch):
    import os
    import socket

    from htnd_gui import portowner

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    try:
        owner = portowner.find_listener(port)
        assert owner is not None and owner.pid == os.getpid() and "python" in owner.name.lower()
        # A different process number than the one shown must never be ended.
        assert "changed" in portowner.end(portowner.Owner(owner.pid + 1, "x"), port)
    finally:
        listener.close()
    assert portowner.find_listener(port) is None
    assert portowner.end(portowner.Owner(1, "x"), port) == ""  # Nothing there any more: nothing to do.


def test_ring_text_for_each_sync_step():
    from htnd_gui import ctl
    from htnd_gui.ui.status_page import sync_ring

    poll = ctl.PollData(ok=True, headers=2_000_000, blocks=0, peers=8)
    assert sync_ring(poll, logparse.Progress(0, None)) == (None, True, "", "Preparing")
    assert sync_ring(poll, logparse.Progress(1, None)) == (None, True, "", "Downloading headers")
    assert sync_ring(poll, logparse.Progress(1, 1)) == (0.01, False, "1%", "Downloading headers")  # What the user saw stuck as "balances".
    assert sync_ring(poll, logparse.Progress(2, None)) == (None, True, "", "Getting balances")
    assert sync_ring(poll, logparse.Progress(3, 63)) == (0.63, False, "63%", "Downloading blocks")
    assert sync_ring(ctl.PollData(ok=True, headers=1000, blocks=500, peers=8), logparse.Progress(3, None))[2] == "50%"  # Without a percentage.
    assert sync_ring(ctl.PollData(ok=True, headers=1, blocks=1, peers=0), logparse.Progress())[3] == "Waiting for peers"
    # After a Quick sync the node has many more headers than blocks, but with no peer nothing is downloading.
    assert sync_ring(ctl.PollData(ok=True, headers=934565, blocks=155909, peers=0), logparse.Progress())[2:] == ("0%", "Waiting for peers")


def test_cards_use_the_log_while_the_first_sync_downloads_headers():
    """Reported: the Headers card stayed at 1 while 98,000 headers were being downloaded."""
    from htnd_gui import ctl
    from htnd_gui.ui.status_page import sync_cards

    stale = ctl.PollData(ok=True, headers=1, blocks=1, daa_score=0, peers=2)  # The node's old chain, as RPC reports it.
    p = logparse.Progress()
    for message in ("PROT: IBD started with peer x and relayBlockHash y", "PROT: Starting IBD with headers proof",
                    "PROT: Downloading headers from x"):
        p = logparse.update(p, message)
    assert sync_cards(stale, p)[1] == ("Headers", "–", "Not started yet", False)
    p = logparse.update(p, "PROT: IBD: Processed 4097 block headers (1%)")
    assert sync_cards(stale, p)[1] == ("Headers", "4,097", "Downloaded so far", False)  # 1% is too coarse to estimate from.
    p = logparse.update(p, "PROT: IBD: Processed 98328 block headers (66%)")
    cards = sync_cards(stale, p)
    assert cards[1] == ("Headers", "98,328", "of about 148,981", False)
    assert cards[2][1] == "–" and cards[3][1] == "–"  # Not the stale 1 and 0.
    p = logparse.update(p, "PROT: Headers downloaded from peer x")
    assert sync_cards(stale, p)[1] == ("Headers", "98,328", "All downloaded", False)
    p = logparse.update(p, "PROT: Starting sync missing block bodies")
    live = ctl.PollData(ok=True, headers=150000, blocks=10, daa_score=99, peers=2)
    assert [c[1] for c in sync_cards(live, p)] == ["2", "150,000", "10", "99"]  # After the commit the node's own counts are right.


def test_a_catch_up_sync_and_an_outside_node_keep_using_the_nodes_counts():
    from htnd_gui import ctl
    from htnd_gui.ui.status_page import sync_cards

    live = ctl.PollData(ok=True, headers=5000, blocks=4000, daa_score=7, peers=3)
    p = logparse.update(logparse.Progress(), "PROT: IBD started with peer x and relayBlockHash y")  # No headers proof: not staged.
    p = logparse.update(p, "PROT: IBD: Processed 4097 block headers (60%)")
    assert [c[1] for c in sync_cards(live, p)] == ["3", "5,000", "4,000", "7"]
    assert [c[1] for c in sync_cards(live, logparse.Progress())] == ["3", "5,000", "4,000", "7"]


# ---- themes and settings for the stats ----

def test_every_theme_is_complete_and_applies():
    from htnd_gui.ui import theme

    for key, chosen in theme.THEMES.items():
        for colour in (chosen.accent, chosen.ok):
            assert len(colour) == 7 and colour.startswith("#") and int(colour[1:], 16) >= 0, (key, colour)
        theme.apply(key)
        assert theme.ACCENT == chosen.accent and theme.OK == chosen.ok and chosen.accent in theme.STYLE
        assert theme.luminance(theme.ACCENT) > 0.3, f"{key}: dark text on the accent must stay readable"
        assert theme.WARN not in (chosen.accent,) or key == "amber"  # Warnings keep their own colour in every theme but amber.
    theme.apply("no-such-theme")
    assert theme.KEY == theme.DEFAULT
    theme.apply(theme.DEFAULT)


def test_a_green_theme_keeps_warnings_amber():
    from htnd_gui.ui import theme

    theme.apply("neon")
    try:
        assert theme.ACCENT == "#39ff14" and theme.WARN == "#f2a93b" and f"border-left: 3px solid {theme.WARN}" in theme.STYLE
    finally:
        theme.apply("amber")


def test_memory_limit_becomes_gomemlimit():
    assert nodeargs.memory_env(settings.Settings()) == {}
    assert nodeargs.memory_env(settings.Settings(memory_limit_gb=8.0)) == {"GOMEMLIMIT": "8192MiB"}
    assert nodeargs.memory_env(settings.Settings(memory_limit_gb=2.5)) == {"GOMEMLIMIT": "2560MiB"}


def test_new_settings_load_and_whole_numbers_are_accepted_as_floats(isolated_home):
    paths.settings_file().write_text(json.dumps({"memory_limit_gb": 8, "disk_warn_gb": 200.5, "theme": "neon", "version": 2}), encoding="utf-8")
    loaded = settings.load()
    assert (loaded.memory_limit_gb, loaded.disk_warn_gb, loaded.theme) == (8.0, 200.5, "neon")
    paths.settings_file().write_text(json.dumps({"memory_limit_gb": True, "version": 2}), encoding="utf-8")
    assert settings.load().memory_limit_gb == 0.0  # A boolean is not a number of gigabytes.


def test_the_pc_sampler_reports_sane_numbers(tmp_path):
    import os

    from htnd_gui import sysstats

    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.bin").write_bytes(b"x" * 1000)
    (tmp_path / "y.bin").write_bytes(b"y" * 234)
    assert sysstats.folder_size(tmp_path) == 1234
    sampler = sysstats.Sampler()
    sampler.sample(os.getpid(), tmp_path)  # The first reading primes the CPU counters.
    stats = sampler.sample(os.getpid(), tmp_path)
    assert 0 <= stats.cpu <= 100 and stats.ram_total > stats.ram_used >= 0 and stats.ram_available > 0
    assert stats.node_ram and stats.node_ram > 10_000_000  # This test process is the "node" here.
    assert stats.disk_total >= stats.disk_free > 0 and stats.data_bytes == 1234
    assert sampler.sample(None, tmp_path / "does" / "not" / "exist").node_ram is None  # A missing folder still works.


def test_ten_fixed_themes_and_one_that_cycles():
    from htnd_gui.ui import theme

    fixed = [key for key in theme.THEMES if key != theme.CYCLE]
    assert len(fixed) == 10 and theme.CYCLE in theme.THEMES
    assert len({theme.THEMES[key].accent for key in fixed}) == 10  # No two alike.


def test_the_cycle_turns_through_the_hues_and_keeps_dark_text_readable():
    from htnd_gui.ui import theme

    assert theme.cycle_colour(0) == theme.cycle_colour(theme.CYCLE_SECONDS)  # A full turn comes back to the start.
    colours = {theme.cycle_colour(step * theme.CYCLE_SECONDS / 24) for step in range(24)}
    assert len(colours) == 24  # Every step is a new colour.
    assert min(theme.luminance(c) for c in colours) > 0.35  # The text on a button never has to flip to white and back.
    third, two_thirds = theme.cycle_colour(theme.CYCLE_SECONDS / 3), theme.cycle_colour(theme.CYCLE_SECONDS * 2 / 3)
    assert int(third[3:5], 16) > int(third[1:3], 16) and int(two_thirds[5:7], 16) > int(two_thirds[1:3], 16)  # Green, then blue.


def test_only_the_cycle_theme_moves():
    from htnd_gui.ui import theme

    theme.apply("amber")
    theme.advance(5.0)
    assert theme.ACCENT == theme.THEMES["amber"].accent and not theme.CYCLING
    theme.apply("cycle")
    try:
        assert theme.CYCLING
        theme.advance(0.0)
        first = theme.ACCENT
        theme.advance(3.0)
        assert theme.ACCENT != first and theme.ACCENT in theme.restyle()  # The style sheet follows the colour.
    finally:
        theme.apply("amber")


def test_data_watch_warns_once_then_daily_and_rearms_below():
    from htnd_gui.diskwatch import DataWatch
    from htnd_gui.sysstats import GB

    watch = DataWatch(remind_after=1000)
    assert not watch.update(None, 10, 0)  # Unreadable size: nothing said.
    assert not watch.update(9 * GB, 10, 1) and not watch.alarm.showing  # Under the limit.
    assert watch.update(11 * GB, 10, 2) and watch.alarm.showing  # Crossed: warn, strip shows.
    assert not watch.update(11 * GB, 10, 500)  # Still over, too soon to repeat.
    assert not watch.update(None, 10, 600) and watch.alarm.showing  # A failed read changes nothing.
    watch.alarm.dismiss()
    assert not watch.alarm.showing  # Dismissed: the strip goes.
    assert watch.update(11 * GB, 10, 1003) and not watch.alarm.showing  # Reminder after a day; the strip stays dismissed.
    assert not watch.update(9.8 * GB, 10, 1100) and watch.alarm.dismissed  # Just under: not clearly below.
    assert not watch.update(10.5 * GB, 10, 1101)
    assert not watch.update(9 * GB, 10, 1102) and not watch.alarm.dismissed  # Clearly below: re-armed.
    assert watch.update(12 * GB, 10, 1103) and watch.alarm.showing  # A new crossing warns at once, strip back.
    watch.alarm.reset()  # The user changed the limit.
    assert watch.update(12 * GB, 10, 1104)
    assert not watch.update(12 * GB, 0, 1105) and not watch.alarm.showing  # Limit off.


def test_drive_watch_line_is_5_gb_or_5_percent_whichever_is_more():
    from htnd_gui.diskwatch import DriveWatch, drive_line
    from htnd_gui.sysstats import GB

    assert drive_line(100 * GB) == 5 * GB  # 5% would be 5 GB: equal.
    assert drive_line(60 * GB) == 5 * GB  # 5% is only 3 GB.
    assert drive_line(1000 * GB) == 50 * GB  # 5% of 1 TB.
    watch = DriveWatch(remind_after=1000)
    assert not watch.update(60 * GB, 1000 * GB, 0)
    assert watch.update(49 * GB, 1000 * GB, 1) and watch.alarm.showing
    assert not watch.update(49 * GB, 1000 * GB, 2)  # Said once.
    assert not watch.update(55 * GB, 1000 * GB, 3) and not watch.alarm.showing  # Above the line; not yet clearly clear.
    assert not watch.update(70 * GB, 1000 * GB, 4)  # Clear (over 1.25 x the line): re-armed.
    assert watch.update(40 * GB, 1000 * GB, 5)  # Trouble again: said at once.


def test_suggested_memory_limit():
    from htnd_gui.sysstats import GB, suggested_limit_gb

    assert suggested_limit_gb(int(15.8 * GB)) == 8  # A "16 GB" PC reports a little less.
    assert suggested_limit_gb(16 * GB) == 8
    assert suggested_limit_gb(int(31.8 * GB)) == 16
    assert suggested_limit_gb(32 * GB) == 16
    assert suggested_limit_gb(64 * GB) == 16  # The cap.
    assert suggested_limit_gb(24 * GB) == 12
    assert suggested_limit_gb(8 * GB) is None  # Too little RAM to suggest anything.
    assert suggested_limit_gb(12 * GB) is None


def test_close_action_setting_is_validated(isolated_home):
    assert settings.Settings().close_action == "ask"
    paths.settings_file().write_text(json.dumps({"close_action": "tray"}), encoding="utf-8")
    assert settings.load().close_action == "tray"
    paths.settings_file().write_text(json.dumps({"close_action": "banana"}), encoding="utf-8")
    assert settings.load().close_action == "ask"


def test_install_returns_the_hashes_of_every_program(isolated_home, tmp_path):
    import hashlib
    import zipfile

    from htnd_gui import download

    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(f"HTND-v1/htnd{EXE}", b"htnd program")
        z.writestr(f"HTND-v1/htnctl{EXE}", b"htnctl program")
        z.writestr(f"HTND-v1/htnwallet{EXE}", b"wallet program")
    hashes = download.install(archive, paths.managed_bin_dir())
    assert hashes == {f"htnd{EXE}": hashlib.sha256(b"htnd program").hexdigest(), f"htnctl{EXE}": hashlib.sha256(b"htnctl program").hexdigest(),
                      f"htnwallet{EXE}": hashlib.sha256(b"wallet program").hexdigest()}
    assert (paths.managed_bin_dir() / f"htnwallet{EXE}").read_bytes() == b"wallet program"


def test_a_release_is_an_update_only_when_it_is_newer():
    from htnd_gui import version

    assert version.is_newer("v2.20.0", "v2.19.3")
    assert version.is_newer("v2.19.10", "v2.19.9")  # Numbers, not text.
    assert not version.is_newer("v2.19.3", "v2.19.3")
    assert not version.is_newer("v2.19.3", "v2.20.0")  # A newer copy is not offered a downgrade.
    assert not version.is_newer("v2.19.3", "")  # Unknown version: nothing is claimed.
    assert version.is_newer("v2.19.3", "nightly") and not version.is_newer("v2.19.3", "2.19.3")  # Unreadable: only a difference counts.


def test_the_installed_version_is_read_from_htnd_exe_itself(tmp_path):
    from htnd_gui import version

    def write(*lines: str) -> None:
        """A script that stands in for htnd: startup lines first, the version last, as the real one prints."""
        if sys.platform == "win32":
            fake.write_text("@echo off\r\n" + "".join(f"echo {line}\r\n" for line in lines), encoding="ascii")
        else:
            fake.write_text("#!/bin/sh\n" + "".join(f"echo '{line}'\n" for line in lines), encoding="ascii")
            fake.chmod(0o755)

    fake = tmp_path / ("htnd.cmd" if sys.platform == "win32" else "htnd")
    write("2026-12-23 [INF] HSATD: starting", "htnd version 2.19.3-c791c1fb5")
    assert version.installed_version(fake) == "v2.19.3"
    write("nothing useful")
    assert version.installed_version(fake) == ""
    assert version.installed_version(tmp_path / "missing") == ""


def test_the_screens_can_be_built_and_their_handlers_exist(isolated_home, monkeypatch):
    """A smoke test: building the window connects every button to a method, so a method that was deleted fails here."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from htnd_gui import node
    from htnd_gui.ui import main_window, theme

    app = QApplication.instance() or QApplication([])
    theme.apply("amber")
    s = settings.Settings()
    window = main_window.MainWindow(s, node.NodeManager(lambda: s), lambda: None, update_checks=False)
    for name in ("_save", "_browse", "_check", "_install_clicked"):
        assert callable(getattr(window.settings_page, name)), name
    window.settings_page.load()
    app.processEvents()
