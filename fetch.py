#!/usr/bin/env python3
"""
ÖRR Daten-Fetcher
=================
Steuert alle Datenquellen und importiert in die SQLite-DB.

Verwendung:
  python fetch.py xmltv --pfad epg.xml       # lokale XMLTV-Datei importieren
  python fetch.py xmltv --url https://...    # XMLTV von URL laden & importieren
  python fetch.py ard   --tage 7             # ARD scrapen
  python fetch.py ts    --tage 14            # Tagesschau-Artikel
  python fetch.py alle  --pfad epg.xml       # alles auf einmal
  python fetch.py alle  --dry-run            # zeigen ohne zu schreiben
  python fetch.py stats                      # DB-Statistik

Docker (im Container):
  docker compose exec webapp python fetch.py xmltv --pfad /app/output/epg.xml
  docker compose exec webapp python fetch.py alle  --pfad /app/output/epg.xml
"""

import argparse
import os
import sys
from datetime import datetime

# Windows-Terminal: UTF-8 erzwingen damit Unicode-Icons funktionieren
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import requests
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from daten_laden import (
    lade_xmltv_datei,
    lade_tagesschau_nachrichten,
    lade_ard_programm,
    XMLTV_DEFAULT_PFAD,
    RELEVANTE_SENDER,
)
from db import importiere_sendungen, importiere_tagesschau, db_statistik

LOG_PFAD = os.path.join(BASE, "output", "fetch.log")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def log(msg: str, level: str = "INFO"):
    icons = {"OK": "✓", "WARN": "⚠", "ERR": "✗", "INFO": "·"}
    ts   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    icon = icons.get(level, "·")
    line = f"[{ts}] {icon} {msg}"
    print(line)
    os.makedirs(os.path.dirname(LOG_PFAD), exist_ok=True)
    with open(LOG_PFAD, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------------------------------------------------------------------------
# XMLTV herunterladen
# ---------------------------------------------------------------------------

def _download_url(url: str, ziel: str) -> bool:
    log(f"Download: {url}")
    try:
        s = requests.Session()
        s.headers["User-Agent"] = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        r = s.get(url, timeout=120, stream=True)
        r.raise_for_status()
        size = 0
        with open(ziel, "wb") as f:
            for chunk in r.iter_content(65536):
                f.write(chunk)
                size += len(chunk)
        log(f"Gespeichert: {ziel}  ({size / 1_048_576:.1f} MB)", "OK")
        return True
    except Exception as e:
        log(f"Download fehlgeschlagen: {e}", "ERR")
        return False


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_xmltv(args):
    pfad = None
    url  = args.url or os.environ.get("XMLTV_URL", "https://xmltv.info/de/epg.xml")

    if url:
        ziel = args.pfad or os.path.join(BASE, "output", "epg.xml")
        if not _download_url(url, ziel):
            return
        pfad = ziel

    elif args.pfad:
        if not os.path.exists(args.pfad):
            log(f"Datei nicht gefunden: {args.pfad}", "ERR")
            return
        pfad = args.pfad
        log(f"Lokale Datei: {pfad}")

    elif os.path.exists(XMLTV_DEFAULT_PFAD):
        pfad = XMLTV_DEFAULT_PFAD
        log(f"Standard-Pfad: {pfad}")

    if not pfad:
        log("Kein XMLTV-Pfad. Bitte --pfad, --url oder XMLTV_URL-Umgebungsvariable setzen.", "ERR")
        log("  Tipp: EPG-Datei von https://xmltv.info/ herunterladen", "INFO")
        return

    items = lade_xmltv_datei(pfad, nur_oerr=True)
    if not items:
        log("Keine ÖRR-Sendungen in der Datei gefunden.", "WARN")
        return
    df = pd.DataFrame(items)
    _zeige_sender_uebersicht(df)
    if not args.dry_run:
        neu = importiere_sendungen(df)
        log(f"Importiert: {neu} neue Sendungen ({len(df)} geladen)", "OK")
    else:
        log(f"[DRY-RUN] {len(df)} Sendungen würden importiert")


def cmd_ard(args):
    log(f"ARD scrapen: letzte {args.tage} Tage (programm.ard.de)...")
    items = lade_ard_programm(tage=args.tage)
    if not items:
        log("ARD-Scrape: keine Daten.", "WARN")
        return
    df = pd.DataFrame(items)
    _zeige_sender_uebersicht(df)
    if not args.dry_run:
        neu = importiere_sendungen(df)
        log(f"Importiert: {neu} neue Sendungen ({len(df)} geladen)", "OK")
    else:
        log(f"[DRY-RUN] {len(df)} Sendungen würden importiert")


def cmd_ts(args):
    log(f"Tagesschau-Artikel laden: letzte {args.tage} Tage...")
    artikel = lade_tagesschau_nachrichten(tage=args.tage)
    if not artikel:
        log("Tagesschau: keine Artikel.", "WARN")
        return
    log(f"Geladen: {len(artikel)} Artikel")
    if not args.dry_run:
        neu = importiere_tagesschau(artikel)
        log(f"Importiert: {neu} neue Artikel", "OK")
    else:
        log(f"[DRY-RUN] {len(artikel)} Artikel würden importiert")


def cmd_stats(_args):
    stats = db_statistik()
    print()
    print("─── Datenbank ─────────────────────────────────")
    labels = {
        "sendungen_gesamt":    "Sendungen gesamt",
        "tagesschau_artikel":  "Tagesschau-Artikel",
        "datum_von":           "Daten von",
        "datum_bis":           "Daten bis",
        "letzter_import":      "Letzter Import",
    }
    for k, label in labels.items():
        print(f"  {label:<22}  {stats.get(k, '-')}")
    print("────────────────────────────────────────────────")
    print()


def cmd_alle(args):
    log("=== Komplett-Update ===")
    cmd_xmltv(args)
    cmd_ard(args)
    cmd_ts(args)
    cmd_stats(args)
    log("=== Fertig ===", "OK")


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def _zeige_sender_uebersicht(df: pd.DataFrame):
    if "sender" not in df.columns:
        return
    uebersicht = df["sender"].value_counts()
    print()
    for sender, n in uebersicht.items():
        wdh = ""
        if "ist_wdh" in df.columns:
            n_wdh = df[df["sender"] == sender]["ist_wdh"].sum()
            if n_wdh > 0:
                wdh = f"  ({n_wdh} Wdh. = {n_wdh/n*100:.0f}%)"
        print(f"  {sender:<20}  {n:>5} Sendungen{wdh}")
    print()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_common(p):
    p.add_argument("--tage",    type=int, default=7,
                   help="Zeitraum in Tagen (Standard: 7)")
    p.add_argument("--dry-run", action="store_true",
                   help="Nichts in DB schreiben, nur anzeigen")


def main():
    parser = argparse.ArgumentParser(
        prog="fetch",
        description="ÖRR Daten-Fetcher — Datenquellen steuern",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # xmltv
    p = sub.add_parser("xmltv", help="XMLTV laden (lokal, URL oder TvProfil online)")
    _add_common(p)
    p.add_argument("--pfad", help="Lokale XMLTV-Datei (.xml/.xmltv)")
    p.add_argument("--url",  help="XMLTV von dieser URL herunterladen")

    # ard
    p = sub.add_parser("ard", help="ARD-Programm scrapen (programm.ard.de)")
    _add_common(p)

    # tagesschau
    p = sub.add_parser("ts", help="Tagesschau-Artikel laden")
    _add_common(p)

    # alle
    p = sub.add_parser("alle", help="Alle Quellen updaten")
    _add_common(p)
    p.add_argument("--pfad", help="Lokale XMLTV-Datei")
    p.add_argument("--url",  help="XMLTV von URL herunterladen")

    # stats
    p = sub.add_parser("stats", help="Datenbank-Statistik anzeigen")
    _add_common(p)

    args = parser.parse_args()
    if not hasattr(args, "pfad"):
        args.pfad = None
    if not hasattr(args, "url"):
        args.url = None

    {
        "xmltv": cmd_xmltv,
        "ard":   cmd_ard,
        "ts":    cmd_ts,
        "alle":  cmd_alle,
        "stats": cmd_stats,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
