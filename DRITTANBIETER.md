# Drittanbieter und Quellen

Der PoE2 Ingame Guide nutzt Daten und Inhalte aus den folgenden Quellen. Die Rechte daran liegen bei den jeweiligen Inhabern. Der Hinweis „Alle Rechte vorbehalten“ im [README](README.md) gilt nur für den eigenen Code und die eigenen Texte der Buildschmiede.

## Grinding Gear Games

Spielbegriffe, Spieldaten sowie die Grafiken für Gegenstände, Gemmen, Passivbaum und Währungen (`app/poe2_build_art.zip`, `app/poe2_currency_art.zip`) stammen aus Path of Exile 2. Sie gehören Grinding Gear Games und werden in diesem kostenlosen Fanprojekt gemäß deren Nutzungsbedingungen verwendet. Dieses Projekt steht in keiner Verbindung zu Grinding Gear Games. Path of Exile ist eine Marke von Grinding Gear Games.

## Datenquellen

| Quelle | Verwendung | Lizenz |
| --- | --- | --- |
| [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) | Handelstexte für den deutsch-englischen Abgleich, ein Währungsicon | MIT, siehe unten |
| [PathOfExile_Translated](https://github.com/gw1108/PathOfExile_Translated/tree/0b5e587d69b433cfe277f5689876951fd1beff47/dist/poe2) | Sprachdaten, extrahiert über RePoE (Stand 4.5.4.3) | MIT, siehe unten |
| [RePoE](https://github.com/repoe-fork/repoe) | Werkzeug, mit dem die Sprachdaten aus dem Spielclient extrahiert wurden. Die Daten selbst gehören Grinding Gear Games. | siehe Repository |
| [PoE2DB](https://poe2db.tw/) | Deutsche und englische Spieltexte zum Abgleich, Belegquelle der Mechanik-Links | öffentlich abrufbare Daten, Quellenangabe |
| [PoE2DB](https://poe2db.tw/us/weightings) | Affix-Gewichte je Tier für den Crafting-Check (`app/poe2_affix_weights.json.gz`), zusammengestellt von Krakenbul (Prohibited Library) aus Recombinator-Daten, gesammelt in Spielversion 0.5; Affixe ohne ermitteltes Gewicht (vor allem die neuen aus 1.0) sind dort als „unweighted“ geführt; dazu die seit 1.0 neuen und entfallenen Affixe je Basis (`app/poe2_craft_supplement.json.gz`, Seitenstand 1.0); Gewichte von Stab-, Zauberstab- und Armbrust-Varianten sind von der allgemeinen Seite übernommen (Näherung) | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/); gilt für diese beiden Datendateien, die unter derselben Lizenz weitergegeben werden |
| [PoE2Wiki](https://www.poe2wiki.net/) | Belegquelle der Mechanik-Links; Mindest-Modlevel der Greater- und Perfect-Währungen; welches Item oder welcher Ort einen dauerhaften Bonus gibt, und die Belohnungsliste der Kampagne (`app/poe2_bonus_items.json`, aus „Quest item“ und „List of quest rewards“; für Spielversion 1.0 mit den Gebiets-, Quest- und Item-Seiten von [PoE2DB](https://poe2db.tw/us/Act_5) abgeglichen und um Akt 5 und 6 ergänzt, Stand 11.12.2026) | Verlinkung; die Bonus-Liste unter [CC BY-NC 3.0](https://creativecommons.org/licenses/by-nc/3.0/) |
| [Path of Exile Trade](https://www.pathofexile.com/trade2) | Handelsligen und Handelsdefinitionen | offizielle Schnittstelle |
| [Path of Exile 2 Wiki (Fextralife)](https://pathofexile2.wiki.fextralife.com/Classes) | Symbole der Grundklassen (`app/class_art/symbols/`), verkleinert; die Grafiken stammen aus Path of Exile 2 und gehören Grinding Gear Games | Quellenangabe |
| [PoE2DB](https://poe2db.tw/us/Druid) | Porträts der Grund- und Aufstiegsklassen aus dem Spiel (`app/class_art/portraits/`), verkleinert; die Grafiken gehören Grinding Gear Games | Quellenangabe |

## Inhalte von Creatorn

| Creator | Inhalt | Quelle |
| --- | --- | --- |
| terence_ | Build „Archon Djinn · Varashta“ mit seinen Varianten | [Mobalytics](https://mobalytics.gg/poe-2/profile/terence-l68q8s/builds/01af72b2-8ac8-47b5-a2b7-9f6657534c63) · [YouTube](https://www.youtube.com/watch?v=VhAG-jEyry8) |

Die Erklärtexte zu den Builds sind eigene Formulierungen der Buildschmiede. Die Originalquellen sind im Guide verlinkt.

## Schriftart

Cinzel steht unter der SIL Open Font License 1.1. Der Lizenztext liegt in [app/fonts/OFL-Cinzel.txt](app/fonts/OFL-Cinzel.txt).

## Lizenztexte

### Exiled Exchange 2

```
MIT License

Copyright (c) 2020 Alexander Drozdov

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### PathOfExile_Translated

```
MIT License

Copyright (c) 2026 George Wang

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
