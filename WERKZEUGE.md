# Runbook Werkzeuge

Diese Variante bringt eigene Werkzeuge als **eigenes Programm** mit. Das Original-Overlay (der Kampagnen-Guide der Buildschmiede) muss dafür nicht laufen. Es lässt sich aber jederzeit dazuschalten.

## Starten

- **Windows:** `Windows/Runbook Werkzeuge starten.cmd`. Fehlt Python, zuerst `Windows/Voraussetzungen installieren.cmd` ausführen.
- **Linux:** `sh Linux/Runbook-Werkzeuge-starten.sh`

Das Original startet wie bisher über seinen eigenen Starter oder über das Zahnrad der Werkzeuge.

**Hinweis zu v.1.0.1 unter Windows:** Im Original fehlt die Datei `app/plattform/windows_shell.py`, sein eigener Starter bricht deshalb ab. Über das Zahnrad der Werkzeuge startet es mit einem Ersatz, nur ohne Tray-Symbol und Sprungliste. Beenden geht über sein Fenster in der Taskleiste. Sobald ein Update die Datei mitbringt, wird wieder die echte genommen.

## Was die Werkzeuge können

| Werkzeug | Bedienung |
| --- | --- |
| **Wer spielt?** Startbildschirm mit Porträt, Level und Spielzeit; kurze Nachfrage nach jedem Login | erscheint von selbst; Rechtsklick auf die Timer → „Charakter wählen …“ |
| **Spielzeit** je Akt und Endgame, aktiv und passiv, mit Analyse | Timer-Leiste anklicken; Rechtsklick für das Menü |
| **Crafting-Check** mit Chancen je Währung, Omen und Risiko | `Strg+Alt+E` über einem Item |
| **Passt zum Build?** mit Build-Auswahl und Suchtext der Phase für die Suche im Spiel | `Strg+Alt+B` über einem Item |
| **Dauerhafte Boni**: kurzer Hinweis beim Betreten eines Kampagnengebiets mit Bonus | erscheint von selbst |

**Builds:** Vorgewählt ist keiner. „Passt zum Build?“ erklärt beim ersten Öffnen, wie du deinen Build importierst: Path of Building 2 (`.xml` oder Code als `.txt`), `.build` aus dem Spiel oder `.json` aus dem Buildschmiede-Editor. Die mitgelieferten Builds der Buildschmiede erscheinen erst, wenn du **„Beispiel-Builds anzeigen“** einschaltest, in der Anleitung oder im Zahnrad-Menü. Builds, die du im Original importierst, erscheinen auch hier.

Unter Windows steht außerdem ein **Symbol im Infobereich der Taskleiste** (unten rechts): Linksklick öffnet die Spielzeit-Analyse, Rechtsklick zeigt das Menü mit allen Schaltern und „Werkzeuge beenden“. Unter Linux gibt es das Symbol noch nicht.

Das **Zahnrad** im Startbildschirm und das Rechtsklick-Menü der Timer schalten das Original-Overlay und den Bonus-Hinweis ein und aus. Dort lassen sich die Werkzeuge auch beenden.

## Technik

- Einstieg: `app/poe2_werkzeuge.py`. Einstellungen: `userdata/poe2_werkzeuge.json`. Fehlerprotokoll: `userdata/werkzeuge_fehler.txt`.
- Die Oberflächen-Bausteine liegen in `app/ui_kit/` (Stil, Grundteile, Bedienelemente, Behälter, Werkzeugfenster).
- Upstream-Module werden nur als Bibliothek genutzt (Designs, Build-Daten, Tastennamen, Hotkeys der Plattform). Die Variante ändert keine Upstream-Datei, deshalb lassen sich Upstream-Updates ohne Konflikte übernehmen.
