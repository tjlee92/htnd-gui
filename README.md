# HTND-gui

A GUI application for Windows and Linux for running a [Hoosat](https://github.com/HoosatNetwork/HTND) node without the command line.
It downloads `htnd` from the official Hoosat releases and runs it unchanged.

## What it does

- Starts and stops the node, and shows its state: syncing, synced, peers, disk use and memory use.
- Downloads `htnd` and its companion programs on first run, and tells you when a newer release is out.
- **Quick sync**: replaces old node data with a recent copy, so a new node catches up in minutes instead of days.
  The copy comes from [HOOSATWORLD](https://quicksync.hoosatworld.net/) (used with the owner's approval).
  It is checked before it replaces anything.
- Restarts the node if it crashes, warns when the disk is nearly full, and can limit the memory the node uses.
- Shows the node's log, with search and filters, and runs common node commands (peers, bans) after asking first.
- Can keep running in the system tray.

## Using it

**Windows:** put `HTND-gui.exe` in a folder of its own and run it. Everything it creates (settings, `htnd.exe`,
the node's data) stays in that folder. Delete the folder to remove it.

The exe is not code-signed, so Windows SmartScreen may warn on first run. Choose **More info**, then **Run anyway**.

**Linux:** unpack the `.tar.gz` into a folder of its own and double-click **Start HTND-gui** (the launcher file). On some
desktops you must first right-click it and choose "Allow Launching". `HTND-gui.sh` does the same, and from a terminal you can
run `./HTND-gui`. A file manager may not start the `HTND-gui` program itself when you double-click it, which is why the launcher
is there. Everything it creates stays in that folder (the node's data is in `htnd-data`). To add it to your applications menu,
run `sh install.sh` (`sh install.sh --remove` undoes it).
Two builds are made: `amd64` (ordinary PCs and servers: Ubuntu 22.04, Debian 12, Fedora 36 and newer) and `aarch64`
(ARM, such as a Raspberry Pi with a 64-bit system: Ubuntu 24.04, Debian 13, Fedora 40 and newer; **not** Raspberry Pi OS "Bookworm").
The aarch64 build has only been tested in an emulated ARM machine (its tests pass, it starts, and it offers the ARM htnd release), not on real ARM hardware.
On a desktop without a system tray (GNOME's default), "Minimize to tray" minimizes the window instead.

It contacts GitHub every hour to check for a newer `htnd`, and to download it. It sends no personal data.

## Building from source

Requires Python 3.13.

```powershell
# Windows: run from source (everything goes in .\dev-home, never in a real folder)
powershell -ExecutionPolicy Bypass -File run.ps1

# Windows: run the tests, then build dist\HTND-gui-v<version>-windows-amd64.exe
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build.ps1` installs the pinned dependencies into a private `.venv` folder. Nothing is installed system-wide.

```sh
# Linux package, built in Docker (from Linux, or from Windows with Docker Desktop):
sh build-linux.sh            # dist/HTND-gui-v<version>-linux-amd64.tar.gz
sh build-linux.sh aarch64    # dist/HTND-gui-v<version>-linux-aarch64.tar.gz (emulated, so slow)
```

Both build scripts run the tests first.

## Credits

- [HTND](https://github.com/HoosatNetwork/HTND), the node this app runs (ISC licence). It is downloaded, not bundled.
- [HOOSATWORLD](https://quicksync.hoosatworld.net/) by Chargn, for the Quick sync archive.
- Built with [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) and [psutil](https://github.com/giampaolo/psutil).

## Licence

GNU General Public License v3.0. See [LICENSE](LICENSE). The licences of the software it includes are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
