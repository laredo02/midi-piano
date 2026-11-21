#!/bin/sh
# Remove what install.sh installed (keeps your settings in ~/.config/piano-gui.json).
set -eu
ID=io.github.laredo02.PianoGui
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
rm -rf "$DATA/piano-gui"
rm -f "$HOME/.local/bin/piano-gui" "$DATA/applications/$ID.desktop" \
      "$DATA/icons/hicolor/scalable/apps/$ID.svg" "$DATA/metainfo/$ID.metainfo.xml"
gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$DATA/applications" 2>/dev/null || true
echo "Uninstalled."
