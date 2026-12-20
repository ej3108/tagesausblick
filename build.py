# Tagesausblick DACH – Web-App fürs Handy
# Holt Schlagzeilen aus frei verfügbaren RSS-Feeds von DACH-Print-/Onlinemedien,
# den Spielplan (OpenLigaDB) und den Wintersport-Kalender (sportschau.de)
# und baut daraus die Seite site/index.html. Läuft ohne Claude, nur mit Python.

import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
JETZT = datetime.now(TZ)
HEUTE = JETZT.date()
MAX_STUNDEN = 36   # nur Meldungen der letzten 36 Stunden
MAX_PRO_QUELLE = 6  # höchstens so viele Meldungen je Quelle und Rubrik
AUSGABE = Path(__file__).parent / "site"

# ---- Stichwörter ---------------------------------------------------------
WORT_DE = r"Deutschland|\bdeutsche[nmrs]?\b|Bundestag|Bundesrat|Bundesregierung|Bundeswehr|Kanzler Merz|\bMerz\b|Berlin|Bayern|Sachsen|Thüringen|Hessen|\bNRW\b|Nordrhein|Niedersachsen|Baden-Württemberg|Brandenburg|Hamburg|Schleswig|Mecklenburg|Saarland|Rheinland|\bCDU\b|\bCSU\b|\bSPD\b|\bAfD\b|\bFDP\b|\bBSW\b"
WORT_AT = r"Österreich|österreichisch|\bWien|Nationalrat|\bÖVP\b|\bFPÖ\b|\bSPÖ\b|\bNeos\b|Kickl|Babler|Stocker|Niederösterreich|Oberösterreich|Steiermark|Kärnten|Tirol|Vorarlberg|Burgenland"
WORT_THEMEN = r"Klima|Umwelt|Erderwärm|Hitze|Dürre|Überschwemm|Flut|Artensterben|Artenschutz|Wald|Ozean|Plastik|Emission|CO2|Gesundheit|Krank|Virus|Viren|Impf|Pandemie|Epidemie|Krebs|Medizin|\bWHO\b|Armut|Hunger|Flücht|Migration|sozial|Sozial|Rente|Pflege|Kinder"
WORT_FUSSBALL = r"Bundesliga|Champions League|Zweitlig|2\. Liga"
WORT_WINTER = r"Biathlon|Biathlet|Skisprung|Skispring|Vierschanzen|Schanze|Skiflug"
AUSSCHLUSS = r"Österreichische Bundesliga|ÖFB"

# Auslandsthemen: steht so etwas im Titel ohne Inlandsbezug, gehört die Meldung nicht nach Deutschland/Österreich
FREMD = r"\bUSA\b|\bUS-|\bAmerika|\bamerikanisch|\bTrump|\bVance\b|\bWashington|Großbritannien|\bBritannien|\bbritisch|\bBriten|\bEngland|\benglisch|\bLondon|House of Lords|\bLabour|\bTories|\bStarmer|\bFrankreich|\bfranzösisch|\bParis\b|\bMacron|\bItalien|\bitalienisch|\bMeloni|\bSpanien|\bspanisch|\bPolen\b|\bpolnisch|\bRussland|\brussisch|\bMoskau|\bPutin|\bUkrain|\bKiew|\bSelenskyj|\bChina|\bchinesisch|\bPeking|\bJapan|\bIndien|\bIsrael|\bGaza|\bNetanjahu|\bIran\b|\biranisch|\bTürkei|\btürkisch|\bErdo[gğ]an|\bUngarn|\bOrb[aá]n|\bNiederlande|\bBelgien|\bSchweden|\bNorwegen|\bDänemark|\bGrönland|\bTschechien|\bSlowakei|\bSerbien|\bGriechenland|\bBrasilien|\bKanada|\bMexiko|\bKuba\b|\bVenezuela|\bSyrien|\bAfrika|\bAustralien|\bSchweiz"
WORT_DE_KERN = r"Deutschland|\bdeutsche[nmrs]?\b|Bundestag|\bBerlin|\bMerz\b|\bCDU\b|\bCSU\b|\bSPD\b|\bAfD\b"
INLAND = {  # Rubrik: (Inlandsstichwörter, Auslandsstichwörter)
    "deutschland": (WORT_DE, f"{FREMD}|{WORT_AT}"),
    "oesterreich": (WORT_AT, f"{FREMD}|{WORT_DE_KERN}"),
}

# Sprache: nur deutschsprachige Meldungen
EN_WOERTER = {"the", "and", "of", "to", "is", "are", "were", "for", "on", "with", "how", "why", "what", "who",
              "his", "her", "their", "this", "that", "has", "have", "from", "after", "says", "said", "it", "its",
              "be", "by", "at", "as", "new", "into", "about", "s"}
DE_WOERTER = {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "von", "zu", "ein", "eine", "einen", "im",
              "auf", "den", "dem", "des", "sich", "wie", "auch", "bei", "nach", "über", "aus", "sind", "wird",
              "werden", "hat", "haben", "sie", "er", "es"}


def englisch(t):
    woerter = re.findall(r"[a-zäöüß]+", t.lower().replace("’", " ").replace("'", " "))
    en = sum(w in EN_WOERTER for w in woerter)
    de = sum(w in DE_WOERTER for w in woerter)
    return en >= 3 and en > de

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]
WORT_TERMIN = rf"\b[Hh]eute\b|am {WOCHENTAGE[HEUTE.weekday()]}|Vorschau|Termin|Gipfel|Abstimmung|Sitzung|Zinsentscheid|\bEZB\b|\bFed\b|\bSNB\b|Anstoß|Anpfiff"


def beide(a, b):
    return f"({a}).*({b})|({b}).*({a})"


# ---- Quellen (nur Print-/Onlinemedien, keine TV-Formate) -----------------
Q = lambda rubrik, medium, url, muss=None, nicht=None: dict(rubrik=rubrik, medium=medium, url=url, muss=muss, nicht=nicht)
QUELLEN = [
    # International: Politik, Umwelt, Gesundheit, Soziales aus aller Welt
    Q("international", "Der Standard", "https://www.derstandard.at/rss/international"),
    Q("international", "SRF News", "https://www.srf.ch/news/bnf/rss/1922"),
    Q("international", "NZZ", "https://www.nzz.ch/international.rss"),
    Q("international", "Spiegel", "https://www.spiegel.de/ausland/index.rss"),
    Q("international", "Spiegel", "https://www.spiegel.de/wissenschaft/index.rss", WORT_THEMEN, f"{WORT_DE}|{WORT_AT}"),
    Q("international", "Der Standard", "https://www.derstandard.at/rss/wissenschaft", WORT_THEMEN, f"{WORT_DE}|{WORT_AT}"),
    Q("international", "NZZ", "https://www.nzz.ch/wissenschaft.rss", WORT_THEMEN, f"{WORT_DE}|{WORT_AT}"),
    # Deutschland
    Q("deutschland", "Spiegel", "https://www.spiegel.de/politik/deutschland/index.rss"),
    Q("deutschland", "n-tv.de", "https://www.n-tv.de/politik/rss", WORT_DE, WORT_AT),
    Q("deutschland", "Spiegel", "https://www.spiegel.de/gesundheit/index.rss", WORT_DE),
    Q("deutschland", "Spiegel", "https://www.spiegel.de/wissenschaft/index.rss", beide(WORT_DE, WORT_THEMEN)),
    Q("deutschland", "n-tv.de", "https://www.n-tv.de/wissen/rss", beide(WORT_DE, WORT_THEMEN)),
    # Österreich
    Q("oesterreich", "Der Standard", "https://www.derstandard.at/rss/inland"),
    Q("oesterreich", "Die Presse", "https://www.diepresse.com/rss/innenpolitik"),
    Q("oesterreich", "Der Standard", "https://www.derstandard.at/rss/gesundheit", WORT_AT),
    Q("oesterreich", "Der Standard", "https://www.derstandard.at/rss/wissenschaft", beide(WORT_AT, WORT_THEMEN)),
    # Fußball: 1. und 2. Bundesliga (Deutschland), Champions League
    Q("fussball", "kicker", "https://newsfeed.kicker.de/news/bundesliga", None, AUSSCHLUSS),
    Q("fussball", "kicker", "https://newsfeed.kicker.de/news/2bundesliga", None, AUSSCHLUSS),
    Q("fussball", "kicker", "https://newsfeed.kicker.de/news/champions-league", None, AUSSCHLUSS),
    Q("fussball", "Spiegel", "https://www.spiegel.de/sport/fussball/index.rss", WORT_FUSSBALL, AUSSCHLUSS),
    Q("fussball", "n-tv.de", "https://www.n-tv.de/sport/fussball/rss", WORT_FUSSBALL, AUSSCHLUSS),
    # Wintersport: nur Biathlon und Skispringen
    Q("wintersport", "kicker", "https://newsfeed.kicker.de/news/wintersport", WORT_WINTER),
    Q("wintersport", "Spiegel", "https://www.spiegel.de/sport/wintersport/index.rss", WORT_WINTER),
    Q("wintersport", "n-tv.de", "https://www.n-tv.de/sport/rss", WORT_WINTER),
    Q("wintersport", "Der Standard", "https://www.derstandard.at/rss/sport", WORT_WINTER),
    Q("wintersport", "SRF Sport", "https://www.srf.ch/sport/bnf/rss/718", WORT_WINTER),
    Q("wintersport", "NZZ", "https://www.nzz.ch/sport.rss", WORT_WINTER),
    # Wirtschaft & Börse
    Q("wirtschaft", "Der Standard", "https://www.derstandard.at/rss/wirtschaft"),
    Q("wirtschaft", "SRF News", "https://www.srf.ch/news/bnf/rss/1926"),
    Q("wirtschaft", "NZZ", "https://www.nzz.ch/wirtschaft.rss"),
    Q("wirtschaft", "Spiegel", "https://www.spiegel.de/wirtschaft/index.rss"),
    Q("wirtschaft", "n-tv.de", "https://www.n-tv.de/wirtschaft/rss"),
]

LIGEN = [
    ("bl1", "1. Bundesliga", "https://www.kicker.de/bundesliga/spieltag"),
    ("bl2", "2. Bundesliga", "https://www.kicker.de/2-bundesliga/spieltag"),
    ("ucl", "Champions League", "https://www.kicker.de/champions-league/spieltag"),
]
KALENDER = [
    ("Biathlon", "https://www.sportschau.de/live-und-ergebnisse/biathlon/kalender"),
    ("Skispringen", "https://www.sportschau.de/live-und-ergebnisse/skispringen/kalender"),
]

RUBRIKEN = [
    ("international", "International", "Politik, Umwelt, Gesundheit und Soziales aus aller Welt."),
    ("deutschland", "Deutschland", ""),
    ("oesterreich", "Österreich", ""),
    ("fussball", "Fußball", "1. und 2. Bundesliga, Champions League, jeweils Männer und Frauen."),
    ("wintersport", "Wintersport", "Biathlon und Skispringen."),
    ("wirtschaft", "Wirtschaft & Börse", "Nur Nachrichten, keine Anlageberatung."),
]

# ---- Hilfsfunktionen -----------------------------------------------------
_cache = {}


def lade(url):
    if url not in _cache:
        letzter = None
        for versuch in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Tagesausblick)"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    _cache[url] = r.read().decode("utf-8", "replace").lstrip("\ufeff")
                break
            except Exception as e:  # noqa: BLE001
                letzter = e
                time.sleep(2)
        else:
            raise letzter
    return _cache[url]


def esc(s):
    return html.escape(s or "", quote=True)


def bereinige(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:217] + "…" if len(s) > 220 else s


def datum_lesen(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s.strip())
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(TZ)


def text_von(el, name):
    n = el.find(name)
    return (n.text or "") if n is not None else ""


def wochentag_kurz(d):
    return WOCHENTAGE[d.weekday()][:2]


# ---- Feeds laden ---------------------------------------------------------
meldungen, fehler, gesehen = [], [], set()
grenze = JETZT - timedelta(hours=MAX_STUNDEN)

for q in QUELLEN:
    try:
        wurzel = ET.fromstring(lade(q["url"]).encode("utf-8"))
        zaehler = 0
        for it in wurzel.iter("item"):
            if zaehler >= MAX_PRO_QUELLE:
                break
            titel = bereinige(text_von(it, "title"))
            link = text_von(it, "link").strip()
            text = bereinige(text_von(it, "description"))
            datum = datum_lesen(text_von(it, "pubDate"))
            if not titel or not link:
                continue
            if datum and datum < grenze:
                continue
            alles = f"{titel} {text}"
            if q["muss"] and not re.search(q["muss"], alles, re.I):
                continue
            if q["nicht"] and re.search(q["nicht"], alles, re.I):
                continue
            if englisch(alles):
                continue
            if q["rubrik"] in INLAND:
                heim, fremd = INLAND[q["rubrik"]]
                if re.search(fremd, titel, re.I) and not re.search(heim, titel, re.I):
                    continue
            schluessel = titel.lower()
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            zaehler += 1
            meldungen.append(dict(rubrik=q["rubrik"], medium=q["medium"], titel=titel, link=link,
                                  text=text, datum=datum, termin=bool(re.search(WORT_TERMIN, alles))))
    except Exception:  # noqa: BLE001
        f = f"{q['medium']} ({dict((r[0], r[1]) for r in RUBRIKEN)[q['rubrik']]}): nicht erreichbar"
        if f not in fehler:
            fehler.append(f)

# ---- Spielplan laden (OpenLigaDB) ----------------------------------------
spiel_bloecke = []
for kurz, name, link in LIGEN:
    try:
        spiele = json.loads(lade(f"https://api.openligadb.de/getmatchdata/{kurz}"))
        for s in spiele:
            s["_zeit"] = datum_lesen(s.get("matchDateTimeUTC") or "") or datetime.fromisoformat(s["matchDateTime"]).replace(tzinfo=TZ)
        heute = sorted((s for s in spiele if s["_zeit"].date() == HEUTE), key=lambda s: s["_zeit"])
        kopf = f'<h3><a href="{esc(link)}" target="_blank" rel="noopener">{esc(name)}</a></h3>'
        if heute:
            zeilen = []
            for s in heute:
                erg = ""
                if s.get("matchIsFinished") and s.get("matchResults"):
                    end = sorted(s["matchResults"], key=lambda r: r.get("resultOrderID", 0))[-1]
                    erg = f' <b>{end["pointsTeam1"]}:{end["pointsTeam2"]}</b>'
                zeilen.append(f'<li>{s["_zeit"]:%H:%M} Uhr · {esc(s["team1"]["teamName"])} – {esc(s["team2"]["teamName"])}{erg} '
                              f'<span class="meta">{esc((s.get("group") or {}).get("groupName", ""))}</span></li>')
            spiel_bloecke.append(kopf + "<ul>" + "".join(zeilen) + "</ul>")
        else:
            nae = sorted((s for s in spiele if s["_zeit"] > JETZT), key=lambda s: s["_zeit"])
            if nae:
                z = nae[0]["_zeit"]
                hinweis = f"Heute keine Spiele. Nächstes Spiel: {wochentag_kurz(z)}, {z:%d.%m., %H:%M} Uhr."
            else:
                hinweis = "Heute keine Spiele. Nächster Termin nicht im Spielplan."
            spiel_bloecke.append(f'{kopf}<p class="leer">{hinweis}</p>')
    except Exception:  # noqa: BLE001
        fehler.append(f"Spielplan {name}: nicht erreichbar")


# ---- Wintersport-Kalender laden (sportschau.de) --------------------------
def zelle(zeile, klasse):
    m = re.search(rf'<td class="{klasse}[^"]*">(.*?)</td>', zeile, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""


winter_bloecke = []
for name, url in KALENDER:
    try:
        seite = lade(url)
        rennen = []
        for m in re.finditer(r'<tr class="[^"]*\bmatch\b[^"]*"[^>]*data-datetime="([^"]+)"[^>]*>(.*?)</tr>', seite, re.S):
            zeile = m.group(2)
            href = (re.search(r'href="([^"]+)"', zeile) or [None, ""])[1]
            if href.startswith("/"):
                href = "https://www.sportschau.de" + href
            zeit = datum_lesen(m.group(1))
            if not zeit:
                continue
            rennen.append(dict(zeit=zeit, ort=zelle(zeile, "competition-name"), wb=zelle(zeile, "round-name"),
                               klasse=zelle(zeile, "competition-gender"), link=href or url))
        if not rennen:
            raise ValueError("keine Daten")
        kopf = f'<h3><a href="{esc(url)}" target="_blank" rel="noopener">{esc(name)}</a></h3>'
        heute = sorted((r for r in rennen if r["zeit"].date() == HEUTE), key=lambda r: r["zeit"])
        if heute:
            zeilen = [f'<li>{r["zeit"]:%H:%M} Uhr · <a href="{esc(r["link"])}" target="_blank" rel="noopener">{esc(r["ort"])}: {esc(r["wb"])}</a> '
                      f'<span class="meta">{esc(r["klasse"])}</span></li>' for r in heute]
            winter_bloecke.append(kopf + "<ul>" + "".join(zeilen) + "</ul>")
        else:
            nae = sorted((r for r in rennen if r["zeit"] > JETZT), key=lambda r: r["zeit"])
            if nae:
                n = nae[0]
                hinweis = (f"Heute keine Wettkämpfe. Nächster: {wochentag_kurz(n['zeit'])}, {n['zeit']:%d.%m., %H:%M} Uhr, "
                           f"{esc(n['ort'])}: {esc(n['wb'])} ({esc(n['klasse'])}).")
            else:
                hinweis = "Heute keine Wettkämpfe. Kein weiterer Termin im Kalender."
            winter_bloecke.append(f'{kopf}<p class="leer">{hinweis}</p>')
    except Exception:  # noqa: BLE001
        fehler.append(f"Kalender {name} (sportschau.de): nicht lesbar")


# ---- HTML bauen ----------------------------------------------------------
def karte(m):
    zeit = f"{m['datum']:%d.%m. %H:%M}" if m["datum"] else ""
    t = f"<p>{esc(m['text'])}</p>" if m["text"] else ""
    return (f'<li><a href="{esc(m["link"])}" target="_blank" rel="noopener">{esc(m["titel"])}</a>{t}'
            f'<span class="meta">{esc(m["medium"])} · {zeit}</span></li>')


def liste(ms):
    if not ms:
        return '<p class="leer">Keine aktuellen Meldungen gefunden.</p>'
    ms = sorted(ms, key=lambda m: m["datum"] or datetime.min.replace(tzinfo=TZ), reverse=True)
    return "<ul>" + "".join(karte(m) for m in ms) + "</ul>"


abschnitte = []
for rid, titel, hinweis in RUBRIKEN:
    ms = [m for m in meldungen if m["rubrik"] == rid]
    h = f'<p class="hinweis">{esc(hinweis)}</p>' if hinweis else ""
    abschnitte.append(f'<section id="{rid}"><h2>{esc(titel)} <small>({len(ms)})</small></h2>{h}{liste(ms)}</section>')

ter_sonst = [m for m in meldungen if m["termin"] and m["rubrik"] not in ("wintersport", "fussball")]
termine = f"""<section id="termine"><h2>Termine des Tages</h2>
<h3 class="unter">Fußball (Spielplan)</h3>
{''.join(spiel_bloecke)}
<h3 class="unter">Biathlon &amp; Skispringen (Kalender: sportschau.de)</h3>
{''.join(winter_bloecke)}
<h3 class="unter">Weitere Termine (aus Meldungen)</h3>
<p class="hinweis">Automatisch gefiltert nach Stichwörtern (z. B. „heute“, „Gipfel“, „EZB“). Keine vollständige Terminliste.</p>
{liste(ter_sonst)}
</section>"""

stand = f"{WOCHENTAGE[JETZT.weekday()]}, {JETZT.day:02d}. {MONATE[JETZT.month - 1]} {JETZT.year}, {JETZT:%H:%M} Uhr"
fehler_html = ('<div class="fehler"><b>Lücken:</b> ' + "; ".join(esc(f) for f in fehler) + "</div>") if fehler else ""

vorlage = (Path(__file__).parent / "vorlage.html").read_text(encoding="utf-8")
seite = (vorlage
         .replace("{{STAND}}", stand)
         .replace("{{STAND_ISO}}", JETZT.isoformat(timespec="minutes"))
         .replace("{{FEHLER}}", fehler_html)
         .replace("{{ABSCHNITTE}}", "\n".join(abschnitte) + "\n" + termine)
         .replace("{{MAX_STUNDEN}}", str(MAX_STUNDEN)))

AUSGABE.mkdir(exist_ok=True)
(AUSGABE / "index.html").write_text(seite, encoding="utf-8")
print(f"{len(meldungen)} Meldungen, {len(fehler)} Lücken: {fehler}")

# Wenn gar nichts geladen werden konnte, Fehler melden (alte Seite bleibt dann online)
if not meldungen:
    sys.exit("Keine einzige Meldung geladen – Seite wird nicht ersetzt.")
