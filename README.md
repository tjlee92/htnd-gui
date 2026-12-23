# HTND-gui

A GUI application for running a [Hoosat](https://github.com/HoosatNetwork/HTND) node without the command line.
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

Put `HTND-gui.exe` in a folder of its own and run it. Everything it creates (settings, `htnd.exe`, the node's data)
stays in that folder. Delete the folder to remove it.

The exe is not code-signed, so Windows SmartScreen may warn on first run. Choose **More info**, then **Run anyway**.

It contacts GitHub every hour to check for a newer `htnd`, and to download it. It sends no personal data.

## Building from source

Requires Windows and Python 3.13 (the `py` launcher).

```powershell
# run from source (everything goes in .\dev-home, never in a real folder)
powershell -ExecutionPolicy Bypass -File run.ps1

# run the tests, then build dist\HTND-gui-v<version>-windows-amd64.exe
powershell -ExecutionPolicy Bypass -File build.ps1
```

`build.ps1` installs the pinned dependencies into a private `.venv` folder. Nothing is installed system-wide.

## Credits

- [HTND](https://github.com/HoosatNetwork/HTND), the node this app runs (ISC licence). It is downloaded, not bundled.
- [HOOSATWORLD](https://quicksync.hoosatworld.net/) by Chargn, for the Quick sync archive.
- Built with [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) and [psutil](https://github.com/giampaolo/psutil).

## Licence

GNU General Public License v3.0. See [LICENSE](LICENSE). The licences of the software it includes are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
