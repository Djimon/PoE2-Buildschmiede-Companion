#!/bin/sh
# Adds "Buildschmiede Runbook" to the application menu of the current user.
# Start: sh Desktop-Eintrag-anlegen.sh
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
app="$here/app"
[ -d "$app" ] || app="$here/../app"
starter="$here/Buildschmiede-Runbook-starten.sh"
chmod +x "$here"/*.sh 2>/dev/null
target="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$target"
cat > "$target/poe2-companion.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Buildschmiede Runbook
Comment=Runbook für Path of Exile 2
Exec=sh "$starter"
Path=$here
Icon=$app/web/images/buildschmiede-runbook.png
Terminal=false
Categories=Game;Utility;
StartupWMClass=Buildschmiede-Runbook
EOF
chmod +x "$target/poe2-companion.desktop" 2>/dev/null
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$target" 2>/dev/null
echo "Menüeintrag angelegt: Buildschmiede Runbook"
