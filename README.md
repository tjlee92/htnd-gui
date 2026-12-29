# HTND-gui

A GUI application for Windows and Linux for running a [Hoosat](https://github.com/HoosatNetwork/HTND) node without the command line.
It downloads `htnd` from the official Hoosat releases and runs it unchanged.

<p align="center"><img src="docs/images/6-synced.png" alt="HTND-gui with a synced node" width="720"></p>

## What it does

- Starts and stops the node, and shows its state: syncing, synced, peers, disk use and memory use.
- Downloads `htnd` and its companion programs on first run, and tells you when a newer release is out.
- **Quick sync**: replaces old node data with a recent copy, so a new node catches up in minutes instead of days.
  The copy comes from [HOOSATWORLD](https://quicksync.hoosatworld.net/) (used with the owner's approval).
  It is checked before it replaces anything.
- Restarts the node if it crashes, warns when the disk is nearly full, and can limit the memory the node uses.
- Shows the node's log, with search and filters, and runs common node commands (peers, bans) after asking first.
- Can keep running in the system tray.

## Step-by-step guide

New to this? Follow these steps. You do not need to type any commands.

**Before you start:** you need a PC with an internet connection and about **10 GB of free disk space** (the blockchain data
grows over time, so more is better). A node works best on a PC that stays on.

1. **Download and open.**
   - **Windows:** create a new folder (for example `C:\Hoosat`), put `HTND-gui.exe` in it, and double-click it.
     If Windows shows a blue "Windows protected your PC" box, click **More info**, then **Run anyway**. This is normal for a
     program that is not code-signed. If Windows asks about the firewall, choose **Allow**.
   - **Linux:** unpack the `.tar.gz` into a new folder and double-click **Start HTND-gui**. If nothing happens, right-click it
     and choose **Allow Launching**, then try again.
2. **Set up.** The first time, a screen called **Set up your node** appears. It shows the `htnd` version it will download
   and the folder where the blockchain data will be stored. The default folder is fine. Click **Download and continue**
   and wait for the download to finish. This happens only once.

   <p align="center"><img src="docs/images/1-first-run.png" alt="The Set up your node screen" width="720"></p>

3. **Start the node.** On the **Status** tab, click the big round button in the middle (**Start node**).

   <p align="center"><img src="docs/images/2-start.png" alt="The Status tab with the node stopped" width="720"></p>

   - If the app offers **Quick sync** (a window like the one below), choose it. It downloads a recent copy of the blockchain, so your node is ready in
     minutes instead of days. It needs about 7 GB of free space while it works. Choose **Normal sync** if you prefer to
     download everything from the network yourself (this takes much longer).

     <p align="center"><img src="docs/images/3-quick-sync-offer.png" alt="The Quick sync offer" width="720"></p>

     <p align="center"><img src="docs/images/4-quick-sync-progress.png" alt="Quick sync downloading" width="720"></p>

4. **Wait while it syncs.** The ring shows a percentage and the step it is on. You can close the window to the tray or
   leave it open. The first sync can take a while; it continues where it left off if you stop and start again.

   <p align="center"><img src="docs/images/5-syncing.png" alt="The node syncing" width="720"></p>

5. **Done.** When the ring says **Synced** (green), your node is working and helping the network. Leave it running.
   The **Peers** number shows how many other nodes it is connected to.

   <p align="center"><img src="docs/images/6-synced.png" alt="A synced node" width="720"></p>

**To stop the node,** click the big round button again (it turns red and says **Stop node**) and confirm. Wait for it to
finish. Do not just switch the PC off while the node runs.

**To close the window,** click the X. The app asks whether to **minimize to the tray** (the node keeps running) or
**exit and stop the node**. Tick **Remember my choice** if you do not want to be asked again. To change it later, open
**Settings**, **When I close the window**.

### What the tabs are for

| Tab | What it is for |
|---|---|
| **Status** | The big button, the sync progress, and your PC's CPU, memory and disk use. Start here. |
| **Peers** | The other nodes you are connected to. |
| **Network** | Facts about the Hoosat network, such as difficulty and supply. |
| **Commands** | For advanced users: run node commands. It asks before anything risky. You can ignore this tab. |
| **Log** | What the node is doing, in words. Look here if something goes wrong. |
| **Settings** | Start the node when the app opens, memory limit, automatic restart, themes, and **Check for updates**. |
| **About** | Version, links and credits. |

### If something goes wrong

- **"Port ... is already in use."** Another node, or another program, is using the same port. Close it, or stop the other
  node, and start again.
- **The numbers stopped moving.** If your internet dropped, the node needs a few minutes to notice. It reconnects by itself
  when the internet is back. Just wait.
- **The node closed with an error.** The app restarts it by itself (a few times). If it keeps failing, open the **Log** tab
  and read the last lines.
- **A new version of `htnd` is out.** A green bar appears under the tabs. Stop the node, open **Settings**, and click
  **Update to** the new version.
- **Disk almost full.** A bar appears under the tabs. Free some space, or move the data folder to a bigger drive.
- **Start over with fresh data.** Right-click the big button to choose **Quick sync** or **Clean sync**. Both delete the
  current node data, so the app asks first.
- **Remove everything.** Close the app (and stop the node), then delete its folder. Nothing is installed elsewhere.

## Installing, in short

**Windows:** put `HTND-gui.exe` in a folder of its own and run it. Everything it creates (settings, `htnd.exe`,
the node's data) stays in that folder. Delete the folder to remove it.

The exe is not code-signed, so Windows SmartScreen may warn on first run. Choose **More info**, then **Run anyway**.

**Linux:** unpack the `.tar.gz` into a folder of its own and double-click **Start HTND-gui** (the launcher file). On some
desktops you must first right-click it and choose "Allow Launching". `HTND-gui.sh` does the same, and from a terminal you can
run `./HTND-gui`. A file manager may not start the `HTND-gui` program itself when you double-click it, which is why the launcher
is there. Everything it creates stays in that folder (the node's data is in `htnd-data`). To add it to your applications menu,
run `sh install.sh` (`sh install.sh --remove` undoes it).
The Linux build is for `amd64` (ordinary 64-bit PCs and servers: Ubuntu 22.04, Debian 12, Fedora 36 and newer). There is no ARM build for now.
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
```

Both build scripts run the tests first.

## Credits

- [HTND](https://github.com/HoosatNetwork/HTND), the node this app runs (ISC licence). It is downloaded, not bundled.
- [HOOSATWORLD](https://quicksync.hoosatworld.net/) by Chargn, for the Quick sync archive.
- Built with [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) and [psutil](https://github.com/giampaolo/psutil).

## Licence

GNU General Public License v3.0. See [LICENSE](LICENSE). The licences of the software it includes are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
