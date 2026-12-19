# Tagesausblick DACH für Ernst und Wolfgang – Web-App fürs Handy

Täglicher Nachrichtenüberblick aus Deutschland, Österreich und der Schweiz.
GitHub holt stündlich zwischen 6 und 22 Uhr (deutsche Zeit) die Meldungen (RSS von Der Standard, Die Presse, SRF, NZZ, Spiegel, n-tv, kicker;
Spielplan OpenLigaDB; Wintersport-Kalender sportschau.de) und veröffentlicht die Seite über GitHub Pages.

- `build.py` – holt die Meldungen und baut `site/index.html`
- `vorlage.html` – Aussehen der Seite
- `site/` – App-Dateien (Symbol, Manifest, Offline-Speicher)
- `.github/workflows/aktualisieren.yml` – Zeitplan (stündlich zwischen 6 und 22 Uhr (deutsche Zeit))
