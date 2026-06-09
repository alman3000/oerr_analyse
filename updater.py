"""
Daten-Updater: Lädt neue Daten und speichert sie in die SQLite-DB.
Wird täglich / wöchentlich per Windows Task Scheduler ausgeführt.

Aufruf:
  python updater.py              # alles updaten
  python updater.py --nur xmltv  # nur XMLTV (wöchentlich)
  python updater.py --nur ts     # nur Tagesschau (täglich)

Windows Task Scheduler (täglich):
  Aktion: python.exe
  Argumente: "C:\\Users\\Bernd\\oerr_analyse\\updater.py" --nur ts
  Starten in: C:\\Users\\Bernd\\oerr_analyse

Windows Task Scheduler (wöchentlich, z.B. montags):
  Argumente: "C:\\Users\\Bernd\\oerr_analyse\\updater.py" --nur xmltv
"""

import sys
import os
import argparse
from datetime import datetime

# Pfad zum Projektordner
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from daten_laden import (
    lade_xmltv_datei, lade_tagesschau_nachrichten,
    lade_ard_programm, XMLTV_DEFAULT_PFAD,
)
from db import importiere_sendungen, importiere_tagesschau, db_statistik
import pandas as pd

LOG_PFAD = os.path.join(BASE, "output", "updater.log")


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    zeile = f"[{ts}] {msg}"
    print(zeile)
    os.makedirs(os.path.dirname(LOG_PFAD), exist_ok=True)
    with open(LOG_PFAD, "a", encoding="utf-8") as f:
        f.write(zeile + "\n")


def update_xmltv(pfad: str = XMLTV_DEFAULT_PFAD):
    """Importiert lokale XMLTV-Datei in die DB."""
    log(f"XMLTV-Import gestartet: {pfad}")
    if not os.path.exists(pfad):
        log(f"FEHLER: Datei nicht gefunden: {pfad}")
        log("  -> Bitte von https://xmltv.info/ herunterladen")
        return 0
    items = lade_xmltv_datei(pfad, nur_oerr=True)
    if not items:
        log("XMLTV: Keine Daten geladen.")
        return 0
    df = pd.DataFrame(items)
    neu = importiere_sendungen(df)
    log(f"XMLTV: {neu} neue Sendungen importiert ({len(items)} geladen)")
    return neu


def update_ard_scrape(tage: int = 7):
    """Scrapt programm.ard.de für die letzten N Tage."""
    log("ARD-Scraping gestartet...")
    items = lade_ard_programm(tage=tage)
    if not items:
        log("ARD-Scrape: Keine Daten geladen.")
        return 0
    df = pd.DataFrame(items)
    neu = importiere_sendungen(df)
    log(f"ARD-Scrape: {neu} neue Sendungen importiert")
    return neu


def update_tagesschau(tage: int = 7):
    """Holt aktuelle Tagesschau-Artikel."""
    log("Tagesschau-Update gestartet...")
    artikel = lade_tagesschau_nachrichten(tage=tage)
    if not artikel:
        log("Tagesschau: Keine Daten geladen.")
        return 0
    neu = importiere_tagesschau(artikel)
    log(f"Tagesschau: {neu} neue Artikel importiert")
    return neu


def zeige_statistik():
    stats = db_statistik()
    log("--- Datenbank-Statistik ---")
    for k, v in stats.items():
        log(f"  {k}: {v}")


def main():
    parser = argparse.ArgumentParser(description="ÖRR Daten-Updater")
    parser.add_argument(
        "--nur",
        choices=["xmltv", "ts", "ard"],
        help="Nur eine Quelle updaten (xmltv / ts / ard)"
    )
    parser.add_argument(
        "--xmltv-pfad",
        default=XMLTV_DEFAULT_PFAD,
        help="Pfad zur lokalen XMLTV-Datei"
    )
    args = parser.parse_args()

    log("=" * 50)
    log("ÖRR Daten-Update gestartet")
    log("=" * 50)

    if args.nur == "xmltv" or args.nur is None:
        update_xmltv(args.xmltv_pfad)

    if args.nur == "ard" or args.nur is None:
        update_ard_scrape(tage=3)

    if args.nur == "ts" or args.nur is None:
        update_tagesschau(tage=7)

    zeige_statistik()
    log("Update abgeschlossen.\n")


if __name__ == "__main__":
    main()
