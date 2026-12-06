#!/bin/sh
# Runbook tools (play time, crafting check, permanent-bonus hint) for Linux (X11 or XWayland).
#
# Start:   sh Runbook-Werkzeuge-starten.sh
# The original overlay (campaign guide) can be switched on from the tools' gear menu.

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
app="$here/app"
[ -f "$app/poe2_werkzeuge.py" ] || app="$here/../app"
if [ ! -f "$app/poe2_werkzeuge.py" ]; then
    echo "app/poe2_werkzeuge.py nicht gefunden: erst das ganze Archiv entpacken."
    exit 1
fi
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys, tkinter; assert sys.version_info >= (3, 10)' 2>/dev/null; then
        python=$candidate
        break
    fi
done
if [ -z "$python" ]; then
    echo "Python 3.10+ mit Tkinter fehlt (Debian/Ubuntu: sudo apt install python3 python3-tk)."
    exit 1
fi
mkdir -p "$app/userdata"
exec "$python" -B "$app/poe2_werkzeuge.py" "$@" 2>>"$app/userdata/werkzeuge_start.log"
