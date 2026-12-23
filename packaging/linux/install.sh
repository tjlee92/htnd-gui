#!/bin/sh
# Adds HTND-gui to your applications menu, for this user only. Nothing is copied or moved:
# the menu entry points at this folder, so keep the folder where it is. HTND-gui keeps its settings, htnd
# and the node's data in this folder too.
# Run it again after moving the folder. To remove the entry: sh install.sh --remove
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
entry="$apps/htnd-gui.desktop"

if [ "${1:-}" = "--remove" ]; then
  rm -f "$entry"
  echo "Removed the menu entry."
  exit 0
fi

mkdir -p "$apps"
cat > "$entry" <<EOT
[Desktop Entry]
Type=Application
Name=HTND-gui
Comment=Run a Hoosat node without the command line
Exec="$here/HTND-gui"
Path=$here
Icon=$here/HTND-gui.png
Terminal=false
Categories=Network;
EOT
chmod +x "$entry"
echo "Added HTND-gui to the applications menu."
