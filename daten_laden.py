"""
Datenbeschaffung für ÖRR-Analyse
==================================
Funktionierende Quellen:

  1. programm.ard.de  – HTML-Scraping (div.b1xvurwx + h3-Struktur)
  2. Tagesschau API   – https://tagesschau.de/api2u/news/
  3. Lokale XMLTV-Datei – von xmltv.info oder per URL heruntergeladen

pip install requests pandas beautifulsoup4 lxml
"""

import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# HTTP-Session
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
    "Accept": "application/json, text/html, */*",
})
TIMEOUT = 15


# ===========================================================================
# QUELLE 1: programm.ard.de  (verifiziert: gibt 200, Struktur bekannt)
# URL: https://programm.ard.de/TV/Programm/Sender?datum=DD.MM.YYYY&hour=0&sender=ID
# Container: div.b1xvurwx | Zeit: erstes Wort | Titel: h3 | Untertitel: div.bc9el0e
# ===========================================================================

ARD_SENDER = {
    "Das Erste":    28106,
    "WDR":          28456,
    "MDR":          28462,
    "NDR":          28480,
    "SWR":          28484,
    "BR":           28434,
    "ONE":          28492,
    "tagesschau24": 28498,
    "Phoenix":      28496,
}


def _scrape_ard_tag(sender_name: str, sender_id: int, tag: date) -> list[dict]:
    """Scrapt ein Tagesprogramm von programm.ard.de mit verifizierter Struktur."""
    url = "https://programm.ard.de/TV/Programm/Sender"
    params = {"datum": tag.strftime("%d.%m.%Y"), "hour": 0, "sender": sender_id}
    try:
        r = SESSION.get(url, params=params, timeout=TIMEOUT)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")

        # Echte Struktur (verifiziert): Container = div.b1xvurwx
        containers = soup.find_all("div", class_="b1xvurwx")
        results = []
        for c in containers:
            # Titel aus h3
            h3 = c.find("h3")
            if not h3:
                continue
            titel = h3.get_text(strip=True)

            # Zeit: div der den Text "HH:MMUhr" enthält
            zeit_text = c.get_text(separator=" ", strip=True)
            zeit_match = re.search(r"(\d{1,2}):(\d{2})\s*Uhr", zeit_text)
            stunde = int(zeit_match.group(1)) if zeit_match else -1
            zeit_str = zeit_match.group(0).replace(" ", "") if zeit_match else ""

            # Untertitel: div mit class bc9el0e (verifiziert)
            untertitel_el = c.find("div", class_=re.compile(r"bc9el0e"))
            untertitel = untertitel_el.get_text(strip=True) if untertitel_el else ""

            results.append({
                "sender":       sender_name,
                "datum":        tag.isoformat(),
                "titel":        titel,
                "untertitel":   untertitel,
                "beschreibung": "",
                "start":        f"{tag.isoformat()}T{stunde:02d}:00" if stunde >= 0 else "",
                "stunde":       stunde,
                "dauer_min":    30,
                "genre":        "",
                "ist_wdh":      False,
                "quelle":       "ard_programm",
            })
        return results
    except Exception as e:
        print(f"  [WARN] ARD-Scrape {sender_name} {tag}: {e}")
        return []


def lade_ard_programm(tage: int = 30) -> list[dict]:
    """Scrapt programm.ard.de für alle ARD-Sender."""
    print("  Lade programm.ard.de...")
    alle = []
    today = date.today()
    for sender_name, sender_id in ARD_SENDER.items():
        for i in range(tage):
            tag = today - timedelta(days=i)
            items = _scrape_ard_tag(sender_name, sender_id, tag)
            alle.extend(items)
            time.sleep(0.4)
        print(f"    {sender_name}: ok")
    print(f"  ARD gesamt: {len(alle)} Sendungen")
    return alle


# ===========================================================================
# QUELLE 2: Tagesschau API  (verifiziert: https://tagesschau.de/api2u/news/)
# Liefert Nachrichtenartikel mit Ressort – gut für Themenanalyse
# ===========================================================================

def lade_tagesschau_nachrichten(tage: int = 30) -> list[dict]:
    """Lädt Tagesschau-Artikel der letzten N Tage."""
    print("  Lade Tagesschau-Nachrichten...")
    alle = []
    today = date.today()

    # API gibt aktuelle News, kein Datum-Filter möglich – holen und filtern
    try:
        r = SESSION.get("https://tagesschau.de/api2u/news/",
                        params={"pageSize": 200}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        cutoff = (today - timedelta(days=tage)).isoformat()

        for item in data.get("news", []):
            datum_raw = item.get("date", "") or ""
            datum = datum_raw[:10] if datum_raw else ""
            if datum < cutoff:
                continue
            alle.append({
                "sender":       "tagesschau",
                "datum":        datum,
                "titel":        item.get("title", ""),
                "untertitel":   item.get("headline", ""),
                "beschreibung": item.get("firstSentence", ""),
                "start":        datum_raw,
                "stunde":       _parse_hour(datum_raw),
                "dauer_min":    0,
                "genre":        item.get("ressort", ""),
                "ist_wdh":      False,
                "quelle":       "tagesschau_api",
            })
    except Exception as e:
        print(f"  [WARN] Tagesschau: {e}")

    print(f"  Tagesschau gesamt: {len(alle)} Artikel")
    return alle


def lade_tagesschau_ressorts(tage: int = 30) -> pd.DataFrame:
    """Auswertung nach Ressort."""
    artikel = lade_tagesschau_nachrichten(tage)
    if not artikel:
        return pd.DataFrame()
    df = pd.DataFrame(artikel)
    return (df["genre"].value_counts()
              .reset_index()
              .rename(columns={"index": "ressort", "genre": "artikel"}))


# ===========================================================================
# QUELLE 3: TvProfil XMLTV  (liefert 403 ohne Referer – mit Referer versuchen)
# https://tvprofil.net/xmltv/?channel=ard
# ===========================================================================

def _parse_xmltv_time(ts: str) -> tuple[str, int]:
    try:
        ts_clean = ts.split()[0]
        dt = datetime.strptime(ts_clean, "%Y%m%d%H%M%S")
        return dt.date().isoformat(), dt.hour
    except Exception:
        return "", -1




# ===========================================================================
# QUELLE 0: Lokale XMLTV-Datei (höchste Priorität, keine Netzwerkprobleme)
# Von xmltv.info oder anderen XMLTV-Quellen heruntergeladen
# ===========================================================================

OERR_CHANNEL_IDS = {
    "DE: Das Erste",
    "DE: ZDF", "DE: ZDFneo", "DE: ZDFinfo",
    "DE: 3sat", "DE: ARTE", "DE: Phoenix", "DE: KiKA",
    "DE: ONE", "DE: Tagesschau24", "DE: ARD alpha",
    "DE: WDR Köln", "DE: WDR Aachen", "DE: WDR Bonn",
    "DE: MDR Sachsen", "DE: MDR Sachsen-Anhalt", "DE: MDR Thüringen",
    "DE: NDR Hamburg", "DE: NDR Niedersachsen",
    "DE: NDR Schleswig-Holstein", "DE: NDR Mecklenburg-Vorpommern",
    "DE: SWR BW", "DE: SWR RP",
    "DE: BR Nord", "DE: BR Süd", "DE:BR", "DE: BR",
}

# Sender-ID -> Kurzname
OERR_CHANNEL_NAMEN = {
    "DE: Das Erste":                "Das Erste",
    "DE: ZDF":                      "ZDF",
    "DE: ZDFneo":                   "ZDF Neo",
    "DE: ZDFinfo":                  "ZDF Info",
    "DE: 3sat":                     "3sat",
    "DE: ARTE":                     "arte",
    "DE: Phoenix":                  "Phoenix",
    "DE: KiKA":                     "KiKA",
    "DE: ONE":                      "ONE",
    "DE: Tagesschau24":             "tagesschau24",
    "DE: ARD alpha":                "ARD alpha",
    "DE: WDR Köln":                 "WDR",
    "DE: MDR Sachsen":              "MDR",
    "DE: NDR Hamburg":              "NDR",
    "DE: SWR BW":                   "SWR",
    "DE: BR Nord":                  "BR",
    "DE: BR Süd":                   "BR",
    "DE:BR":                        "BR",
    "DE: BR":                       "BR",
}


def lade_xmltv_datei(pfad: str, nur_oerr: bool = True) -> list[dict]:
    """
    Liest eine lokale XMLTV-Datei (z.B. von xmltv.info heruntergeladen).
    Filtert optional auf ÖRR-Kanäle.
    """
    print(f"  Lese XMLTV-Datei: {pfad}")
    try:
        tree = ET.parse(pfad)
        root = tree.getroot()
    except Exception as e:
        print(f"  [FEHLER] XMLTV-Datei nicht lesbar: {e}")
        return []

    # Alle Channel-IDs sammeln (mit UTF-8 Normalisierung)
    channel_map = {}
    for ch in root.findall("channel"):
        cid = ch.get("id", "")
        name = (ch.findtext("display-name") or cid).strip()
        channel_map[cid] = name

    results = []
    skipped = 0
    for prog in root.findall("programme"):
        channel_id = prog.get("channel", "")
        channel_name = channel_map.get(channel_id, channel_id)

        # Explizit ausgeschlossene Nicht-ÖRR-Sender
        _AUSGESCHLOSSEN = {
            "euronews", "sky one", "sky news", "sky sport", "sky cinema",
            "rtl", "sat.1", "sat1", "pro7", "prosieben", "vox", "kabel eins",
            "sixx", "tele 5", "tv24", "n24", "n-tv",
        }
        if any(ex in channel_name.lower() for ex in _AUSGESCHLOSSEN):
            skipped += 1
            continue

        # ÖRR-Filter: exakte ID oder Keyword im Namen
        if nur_oerr:
            ist_oerr = (
                channel_id in OERR_CHANNEL_IDS
                or channel_id in OERR_CHANNEL_NAMEN
                or any(k in channel_name.lower() for k in [
                    "das erste", "zdf", "ard", "wdr", "mdr", "ndr", "swr",
                    "br nord", "br süd", "phoenix", "3sat", "arte", "kika",
                    "one", "tagesschau", "zdfneo", "zdfinfo",
                ])
            )
            if not ist_oerr:
                skipped += 1
                continue

        # Titel prüfen – Platzhalter wie "IPTV-EPG.org" überspringen
        titel_raw = (prog.findtext("title") or "").strip()
        if not titel_raw or "iptv-epg" in titel_raw.lower() or "epg.org" in titel_raw.lower():
            skipped += 1
            continue

        start_raw = prog.get("start", "")
        stop_raw  = prog.get("stop", "")
        datum, stunde = _parse_xmltv_time(start_raw)
        _, stop_h     = _parse_xmltv_time(stop_raw)

        # Dauer in Minuten
        try:
            from datetime import datetime as _dt
            t1 = _dt.strptime(start_raw.split()[0], "%Y%m%d%H%M%S")
            t2 = _dt.strptime(stop_raw.split()[0],  "%Y%m%d%H%M%S")
            dauer_min = max(0, int((t2 - t1).total_seconds() / 60))
        except Exception:
            dauer_min = 30

        kategorie = (prog.findtext("category") or "").strip()
        ist_wdh   = prog.find("previously-shown") is not None
        prod_jahr = (prog.findtext("date") or "")[:4]

        # Sender-Kurzname: erst Lookup, dann Präfix-Normalisierung
        sender = OERR_CHANNEL_NAMEN.get(channel_id, channel_name)
        # Regionalprogramme auf Hauptsender reduzieren:
        # "DE: NDR Schleswig-Holstein" → "NDR", "DE: WDR Köln" → "WDR" etc.
        _PREFIX_MAP = [
            ("DE: NDR", "NDR"), ("DE: WDR", "WDR"), ("DE: MDR", "MDR"),
            ("DE: SWR", "SWR"), ("DE: BR",  "BR"),  ("DE: RBB", "RBB"),
            ("DE: SR",  "SR"),  ("DE: HR",  "HR"),
            ("NDR ",    "NDR"), ("WDR ",    "WDR"), ("MDR ",    "MDR"),
            ("SWR ",    "SWR"), ("BR ",     "BR"),
        ]
        for prefix, kurzname in _PREFIX_MAP:
            if sender.startswith(prefix):
                sender = kurzname
                break

        # Letzte Sicherheitslinie: nur echte ÖRR-Sender importieren
        if sender not in RELEVANTE_SENDER:
            skipped += 1
            continue

        results.append({
            "sender":       sender,
            "channel_id":   channel_id,
            "datum":        datum,
            "titel":        titel_raw,
            "untertitel":   (prog.findtext("sub-title") or "").strip(),
            "beschreibung": (prog.findtext("desc") or "").strip(),
            "start":        start_raw,
            "stunde":       stunde,
            "dauer_min":    dauer_min,
            "genre":        kategorie,
            "prod_jahr":    prod_jahr,
            "ist_wdh":      ist_wdh,
            "quelle":       "xmltv_lokal",
        })

    print(f"  XMLTV: {len(results)} ÖRR-Sendungen geladen "
          f"({skipped} Nicht-ÖRR übersprungen)")
    return results


# ===========================================================================
# HAUPTFUNKTION: Alle Quellen kombiniert
# ===========================================================================

# Ausschließlich Rundfunkbeitrag-finanzierte TV-Sender.
# Quellen: ARD-Satzung, ZDF-Staatsvertrag, Rundfunkstaatsvertrag.
# Explizit NICHT enthalten: ORF (AT), SRF (CH), Sky, Privatsender.
RELEVANTE_SENDER = {
    # ARD – Das Erste
    "Das Erste",
    # ARD – Dritte Programme (9 Landesrundfunkanstalten)
    "WDR", "NDR", "MDR", "SWR", "BR", "RBB", "SR", "HR",
    # ARD – Digitalkanäle
    "ONE", "tagesschau24", "ARD alpha",
    # ZDF – Hauptprogramm + Digitalkanäle
    "ZDF", "ZDF Neo", "ZDF Info",
    # Gemeinschaftssender ARD/ZDF
    "Phoenix", "KiKA",
    # Gemeinschaftssender ARD/ZDF + int. Partner
    "3sat",   # ZDF/ORF/SRF – ZDF ist federführend, Beitrags-finanziert
    "arte",   # ARD/ZDF/France Télévisions – deutscher Anteil beitragsfinanziert
    # Intern: Tagesschau-API-Daten
    "tagesschau",
}

# Nachrichtensendungen, die erwartungsgemäß täglich/mehrfach laufen.
# Diese werden in der Dauerschleifen-Analyse AUSGESCHLOSSEN – stattdessen
# gibt es für sie eine eigene Themen-/Agenda-Analyse.
NACHRICHTEN_FORMATE = {
    # ARD-Nachrichten (alle Varianten)
    "Tagesschau", "tagesschau", "Tagesschau-Nachrichten",
    "Tagesthemen", "Nachtmagazin",
    "MDR aktuell", "NDR aktuell", "WDR aktuell",
    "BR aktuell", "SWR aktuell", "hr aktuell", "rbb aktuell",
    # ZDF-Nachrichten
    "heute", "heute Nacht", "heute-journal", "heute journal",
    # Sport-Nachrichtenformate (tägliche Zusammenfassungen)
    "Sportschau", "Sportschau Bundesliga", "Sportschau live",
    "Sport im Ersten", "aktuelles sportstudio",
    # Phoenix / tagesschau24
    "Phoenix aktuell", "phoenix vor ort",
    "Brennpunkt",
}

# Standard-Pfad zur lokalen XMLTV-Datei
XMLTV_DEFAULT_PFAD = r"C:\Users\Bernd\Downloads\epg.xml"


def lade_alle_daten(tage: int = 30,
                    quellen: Optional[list[str]] = None,
                    cache_pfad: Optional[str] = None,
                    xmltv_pfad: Optional[str] = None) -> pd.DataFrame:
    """
    Lädt Programmdaten. Priorität:
      1. Lokale XMLTV-Datei (Downloads/epg.xml oder xmltv_pfad)
      2. programm.ard.de Scraping
      3. Tagesschau API

    cache_pfad: wenn angegeben, wird zuerst gecacht geladen (kein erneuter Download)
    xmltv_pfad: Pfad zur lokalen .xml/.xmltv-Datei
    """
    import os

    # Cache prüfen
    if cache_pfad and os.path.exists(cache_pfad):
        print(f"  Nutze Cache: {cache_pfad}")
        df = pd.read_csv(cache_pfad, encoding="utf-8-sig")
        print(f"  {len(df)} Sendungen aus Cache geladen.")
        return df

    alle = []

    # --- Priorität 1: Lokale XMLTV-Datei ---
    pfad = xmltv_pfad or XMLTV_DEFAULT_PFAD
    if os.path.exists(pfad):
        print(f"\n[Quelle 1] Lokale XMLTV-Datei: {pfad}")
        items = lade_xmltv_datei(pfad, nur_oerr=True)
        alle.extend(items)
    else:
        print(f"  [INFO] Keine lokale XMLTV-Datei unter {pfad}")
        print(f"         Tipp: Datei von https://xmltv.info/ herunterladen")

    # --- Priorität 2: ARD Scraping (falls XMLTV leer oder zu alt) ---
    if not alle:
        print("\n[Quelle 2] programm.ard.de Scraping...")
        try:
            alle.extend(lade_ard_programm(min(tage, 14)))
        except Exception as e:
            print(f"  [FEHLER] ARD-Scrape: {e}")

    # --- Priorität 3: Tagesschau API (für Themenanalyse) ---
    print("\n[Quelle 3] Tagesschau-Nachrichten API...")
    try:
        alle.extend(lade_tagesschau_nachrichten(tage))
    except Exception as e:
        print(f"  [FEHLER] Tagesschau: {e}")

    if not alle:
        print("\n[FEHLER] Keine Daten geladen.")
        return pd.DataFrame()

    df = pd.DataFrame(alle)

    # Standardisierung
    df["datum"]     = df["datum"].fillna("").astype(str)
    df["stunde"]    = pd.to_numeric(df.get("stunde", -1),
                                    errors="coerce").fillna(-1).astype(int)
    df["dauer_min"] = pd.to_numeric(df.get("dauer_min", 30),
                                    errors="coerce").fillna(30)
    df["ist_wdh"]   = df.get("ist_wdh", False).fillna(False).astype(bool)
    df["genre"]     = df.get("genre", "").fillna("")
    df["prod_jahr"] = df.get("prod_jahr", "").fillna("")

    # Auf relevante ÖRR-Sender filtern
    if "sender" in df.columns:
        df = df[df["sender"].isin(RELEVANTE_SENDER)].copy()

    # Duplikate entfernen
    df = df.drop_duplicates(
        subset=["sender", "datum", "titel", "stunde"]
    ).reset_index(drop=True)

    n_quellen = df["quelle"].nunique() if "quelle" in df.columns else 1
    print(f"\n  Gesamt: {len(df)} eindeutige ÖRR-Sendungen aus {n_quellen} Quellen")

    # Cache schreiben
    if cache_pfad:
        df.to_csv(cache_pfad, index=False, encoding="utf-8-sig")
        print(f"  Gespeichert: {cache_pfad}")

    return df


# ===========================================================================
# Hilfsfunktionen (intern)
# ===========================================================================

def _parse_hour(raw: str) -> int:
    """Extrahiert Stunde aus ISO-Timestamp, XMLTV-Timestamp oder HH:MM."""
    raw = str(raw)
    try:
        if "T" in raw:
            return int(raw.split("T")[1][:2])
        if len(raw) >= 14 and raw[:8].isdigit():
            return int(raw[8:10])
        if re.match(r"\d{1,2}:\d{2}", raw):
            return int(raw.split(":")[0])
    except Exception:
        pass
    return -1


# ===========================================================================
# Schnelltest
# ===========================================================================

if __name__ == "__main__":
    print("=== Datenquellen-Test ===\n")

    print("[1] Lokale XMLTV-Datei:")
    items = lade_xmltv_datei(XMLTV_DEFAULT_PFAD)
    if items:
        for it in items[:3]:
            print(f"  {it['sender']} | {it['datum']} | {it['titel'][:50]}")
    else:
        print("  -> Keine Daten")

    print("\n[2] Tagesschau API:")
    news = lade_tagesschau_nachrichten(3)
    if news:
        for n in news[:3]:
            print(f"  {n['datum']} | {n['titel'][:60]}")
    else:
        print("  -> Keine Daten")

    print("\n[3] ARD Scraping (Das Erste, heute):")
    ard = _scrape_ard_tag("Das Erste", 28106, date.today())
    if ard:
        for a in ard[:3]:
            print(f"  {a['stunde']:02d}h | {a['titel'][:60]}")
    else:
        print("  -> Keine Daten")
