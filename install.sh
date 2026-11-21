#!/bin/sh
# Install piano-gui for the current user (no root needed).
#   - a private venv in ~/.local/share/piano-gui/venv that can see the
#     system PyGObject/GTK (hence --system-site-packages)
#   - the `piano-gui` command in ~/.local/bin
#   - the desktop entry, icon and AppStream metadata in ~/.local/share
set -eu
cd "$(dirname "$0")"

ID=io.github.laredo02.PianoGui
PY=${PYTHON:-/usr/bin/python3}
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
VENV=$DATA/piano-gui/venv
BIN=$HOME/.local/bin

"$PY" -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' 2>/dev/null || {
    echo "Missing GTK 4 / libadwaita Python bindings for $PY." >&2
    echo "Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2
    exit 1
}
command -v fluidsynth >/dev/null || echo "warning: fluidsynth not found (sudo apt install fluidsynth)" >&2
command -v aconnect >/dev/null || echo "warning: aconnect not found (sudo apt install alsa-utils)" >&2

rm -rf "$VENV"
"$PY" -m venv --system-site-packages "$VENV"
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check .

mkdir -p "$BIN" "$DATA/applications" "$DATA/icons/hicolor/scalable/apps" "$DATA/metainfo"
ln -sf "$VENV/bin/piano-gui" "$BIN/piano-gui"
install -m644 "data/$ID.desktop" "$DATA/applications/$ID.desktop"
install -m644 "data/icons/hicolor/scalable/apps/$ID.svg" "$DATA/icons/hicolor/scalable/apps/$ID.svg"
install -m644 "data/$ID.metainfo.xml" "$DATA/metainfo/$ID.metainfo.xml"
gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$DATA/applications" 2>/dev/null || true

echo "Installed. Run 'piano-gui' or open 'Piano' from the app menu."
case ":$PATH:" in *":$BIN:"*) ;; *) echo "note: $BIN is not in your PATH" ;; esac
