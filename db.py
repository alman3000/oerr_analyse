"""
SQLite-Datenbank für akkumulierte ÖRR-Programmdaten.
Ermöglicht historische Analysen über mehrere Wochen/Monate.
"""

import sqlite3
import os
import pandas as pd
from datetime import date, datetime

DB_PFAD = os.path.join(os.path.dirname(__file__), "output", "oerr.db")


def get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PFAD), exist_ok=True)
    conn = sqlite3.connect(DB_PFAD)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS sendungen (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            sender        TEXT NOT NULL,
            datum         TEXT NOT NULL,
            titel         TEXT NOT NULL,
            untertitel    TEXT,
            beschreibung  TEXT,
            stunde        INTEGER,
            dauer_min     INTEGER,
            genre         TEXT,
            prod_jahr     TEXT,
            ist_wdh       INTEGER DEFAULT 0,
            quelle        TEXT,
            importiert_am TEXT,
            UNIQUE(sender, datum, titel, stunde)
        );

        CREATE TABLE IF NOT EXISTS tagesschau_artikel (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            datum         TEXT NOT NULL,
            titel         TEXT NOT NULL,
            ressort       TEXT,
            beschreibung  TEXT,
            importiert_am TEXT,
            UNIQUE(datum, titel)
        );

        CREATE TABLE IF NOT EXISTS import_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            zeitpunkt  TEXT NOT NULL,
            quelle     TEXT NOT NULL,
            anzahl     INTEGER,
            status     TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_sendungen_datum   ON sendungen(datum);
        CREATE INDEX IF NOT EXISTS idx_sendungen_sender  ON sendungen(sender);
        CREATE INDEX IF NOT EXISTS idx_sendungen_genre   ON sendungen(genre);
        CREATE INDEX IF NOT EXISTS idx_ts_datum          ON tagesschau_artikel(datum);
        """)


def importiere_sendungen(df: pd.DataFrame) -> int:
    """
    Fügt Sendungen in die DB ein.
    XMLTV-Daten (quelle=xmltv_lokal) überschreiben bestehende Einträge,
    damit ist_wdh, genre und beschreibung aktualisiert werden.
    Andere Quellen ignorieren Duplikate.
    Gibt Anzahl betroffener Zeilen zurück.
    """
    init_db()
    jetzt = datetime.now().isoformat()
    neu = 0
    with get_conn() as conn:
        for _, row in df.iterrows():
            try:
                quelle = str(row.get("quelle", ""))
                # XMLTV überschreibt: liefert ist_wdh, genre, beschreibung
                befehl = (
                    "INSERT OR REPLACE" if quelle == "xmltv_lokal"
                    else "INSERT OR IGNORE"
                )
                conn.execute(f"""
                    {befehl} INTO sendungen
                    (sender, datum, titel, untertitel, beschreibung,
                     stunde, dauer_min, genre, prod_jahr, ist_wdh, quelle, importiert_am)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    str(row.get("sender", "")),
                    str(row.get("datum", "")),
                    str(row.get("titel", "")),
                    str(row.get("untertitel", "")),
                    str(row.get("beschreibung", "")),
                    int(row.get("stunde", -1)),
                    int(row.get("dauer_min", 30)),
                    str(row.get("genre", "")),
                    str(row.get("prod_jahr", "")),
                    int(bool(row.get("ist_wdh", False))),
                    quelle,
                    jetzt,
                ))
                neu += conn.execute("SELECT changes()").fetchone()[0]
            except Exception:
                pass
        conn.execute("""
            INSERT INTO import_log (zeitpunkt, quelle, anzahl, status)
            VALUES (?, 'sendungen', ?, 'ok')
        """, (jetzt, neu))
    return neu


def importiere_tagesschau(artikel: list[dict]) -> int:
    init_db()
    jetzt = datetime.now().isoformat()
    neu = 0
    with get_conn() as conn:
        for a in artikel:
            try:
                conn.execute("""
                    INSERT OR IGNORE INTO tagesschau_artikel
                    (datum, titel, ressort, beschreibung, importiert_am)
                    VALUES (?,?,?,?,?)
                """, (
                    str(a.get("datum", "")),
                    str(a.get("titel", "")),
                    str(a.get("genre", "")),
                    str(a.get("beschreibung", "")),
                    jetzt,
                ))
                neu += conn.execute("SELECT changes()").fetchone()[0]
            except Exception:
                pass
        conn.execute("""
            INSERT INTO import_log (zeitpunkt, quelle, anzahl, status)
            VALUES (?, 'tagesschau', ?, 'ok')
        """, (jetzt, neu))
    return neu


_SENDUNGEN_COLS_SLIM = (
    "sender, datum, titel, untertitel, stunde, dauer_min, genre, ist_wdh"
)
_SENDUNGEN_COLS_VOLL = _SENDUNGEN_COLS_SLIM + ", beschreibung"


def _build_where(tage: int | None, sender: list[str] | None) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    if tage is not None:
        cutoff_str = date.fromordinal(date.today().toordinal() - tage).isoformat()
        clauses.append("datum >= ?")
        params.append(cutoff_str)
    if sender:
        placeholders = ",".join("?" * len(sender))
        clauses.append(f"sender IN ({placeholders})")
        params.extend(sender)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def lade_sendungen(tage: int | None = 30,
                   sender: list[str] = None,
                   mit_beschreibung: bool = False) -> pd.DataFrame:
    """Lädt Sendungen.
    tage=None → kein Datum-Filter.
    mit_beschreibung=True → beschreibung-Spalte mitladen (langsamer)."""
    init_db()
    cols = _SENDUNGEN_COLS_VOLL if mit_beschreibung else _SENDUNGEN_COLS_SLIM
    where, params = _build_where(tage, sender)
    with get_conn() as conn:
        df = pd.read_sql_query(
            f"SELECT {cols} FROM sendungen {where}",
            conn, params=params,
        )
    return df


def lade_wdh_agg(tage: int | None = 30) -> pd.DataFrame:
    """Wiederholungsanalyse via GROUP BY – kein Rohdaten-Load.
    Gibt (sender, titel, genre, ausstrahlungen, tage_count, erst_datum, letzt_datum) zurück."""
    init_db()
    where, params = _build_where(tage, None)
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, titel, genre,
                   COUNT(*)              AS ausstrahlungen,
                   COUNT(DISTINCT datum) AS tage_count,
                   MIN(datum)            AS erst_datum,
                   MAX(datum)            AS letzt_datum,
                   SUM(dauer_min)        AS dauer_sum
            FROM sendungen {where}
            GROUP BY sender, titel, genre
        """, conn, params=params)
    return df


def lade_wdh_heatmap(tage: int | None = 30) -> pd.DataFrame:
    """Tägliche Ausstrahlungszählung für Heatmap: (sender, titel, datum, n)."""
    init_db()
    where, params = _build_where(tage, None)
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, titel, datum, COUNT(*) AS n
            FROM sendungen {where}
            GROUP BY sender, titel, datum
        """, conn, params=params)
    return df


def lade_episoden_detail(tage: int | None = 30,
                        titel_suche: str = "",
                        sender: list[str] | None = None) -> pd.DataFrame:
    """Deduplizierte Episodenliste mit Beschreibung und Produktionsjahr.
    Nur Einträge mit vorhandener Beschreibung oder prod_jahr werden zurückgegeben.
    Liefert: sender, titel, untertitel, beschreibung, prod_jahr, ausstrahlungen, letzt_datum"""
    init_db()
    clauses: list[str] = []
    params: list = []
    if tage is not None:
        cutoff_str = date.fromordinal(date.today().toordinal() - tage).isoformat()
        clauses.append("datum >= ?")
        params.append(cutoff_str)
    if sender:
        placeholders = ",".join("?" * len(sender))
        clauses.append(f"sender IN ({placeholders})")
        params.extend(sender)
    if titel_suche:
        clauses.append("LOWER(titel) LIKE ?")
        params.append(f"%{titel_suche.lower()}%")
    # Nur Einträge mit Beschreibung oder Produktionsjahr
    clauses.append(
        "(beschreibung != '' AND beschreibung IS NOT NULL OR "
        " prod_jahr != '' AND prod_jahr IS NOT NULL AND prod_jahr != 'None')"
    )
    where = "WHERE " + " AND ".join(clauses)
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, titel, untertitel, beschreibung,
                   prod_jahr,
                   COUNT(*)    AS ausstrahlungen,
                   MAX(datum)  AS letzt_datum
            FROM sendungen {where}
            GROUP BY sender, titel, untertitel, beschreibung, prod_jahr
            ORDER BY ausstrahlungen DESC
        """, conn, params=params)
    return df


def lade_doku_jahre(tage: int | None = 30) -> pd.DataFrame:
    """Produktionsjahr-Verteilung für Dokumentations-Sendungen pro Sender.
    Nur Einträge mit gültigem prod_jahr (4-stellig, >= 1950)."""
    init_db()
    where, params = _build_where(tage, None)
    # Ergänze prod_jahr-Filter
    year_clause = (
        "AND prod_jahr GLOB '[12][0-9][0-9][0-9]' "
        "AND CAST(prod_jahr AS INTEGER) >= 1950"
    )
    doku_clause = (
        "AND (LOWER(genre) LIKE '%doku%' OR LOWER(genre) LIKE '%geschichte%' "
        "     OR LOWER(genre) LIKE '%wissen%' OR LOWER(genre) LIKE '%natur%' "
        "     OR LOWER(titel) LIKE '%terra x%' OR LOWER(titel) LIKE '%history%' "
        "     OR LOWER(titel) LIKE '%universum%' OR LOWER(titel) LIKE '%quarks%' "
        "     OR LOWER(titel) LIKE '%37 grad%')"
    )
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, CAST(prod_jahr AS INTEGER) AS jahr, COUNT(*) AS n
            FROM sendungen {where} {year_clause} {doku_clause}
            GROUP BY sender, jahr
            ORDER BY sender, jahr
        """, conn, params=params)
    return df


def lade_sendungen_kompakt(tage: int | None = 30,
                          sender: list[str] = None) -> pd.DataFrame:
    """Kompakt-Aggregat: GROUP BY (sender, titel, untertitel, genre, stunde).
    Gibt n (Ausstrahlungen) und dauer_min (Summe) zurück.
    Viel kleiner als Rohdaten – geeignet für Zielgruppen- und Vielfalt-Analyse."""
    init_db()
    where, params = _build_where(tage, sender)
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, titel, untertitel, genre, stunde,
                   COUNT(*)       AS n,
                   SUM(dauer_min) AS dauer_min
            FROM sendungen {where}
            GROUP BY sender, titel, untertitel, genre, stunde
        """, conn, params=params)
    return df


def lade_datum_titel_agg(tage: int | None = 30) -> pd.DataFrame:
    """GROUP BY (datum, titel, untertitel) – für Themen-Zyklen-Chart.
    Gibt n (Ausstrahlungen je Tag+Titel) zurück."""
    init_db()
    where, params = _build_where(tage, None)
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT datum, titel, untertitel, COUNT(*) AS n
            FROM sendungen {where}
            GROUP BY datum, titel, untertitel
        """, conn, params=params)
    return df


def lade_agg(tage: int | None = 30,
             sender: list[str] = None) -> pd.DataFrame:
    """Vorgruppiert nach (sender, genre, stunde) – für Dashboard-Charts.
    Typisch 1-2k Zeilen statt 50-200k Rohdaten."""
    init_db()
    where_clauses: list[str] = []
    params: list = []
    if tage is not None:
        cutoff_str = date.fromordinal(date.today().toordinal() - tage).isoformat()
        where_clauses.append("datum >= ?")
        params.append(cutoff_str)
    if sender:
        placeholders = ",".join("?" * len(sender))
        where_clauses.append(f"sender IN ({placeholders})")
        params.extend(sender)
    where = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    with get_conn() as conn:
        df = pd.read_sql_query(f"""
            SELECT sender, genre, stunde,
                   COUNT(*)       AS n,
                   SUM(ist_wdh)   AS wdh_sum,
                   SUM(dauer_min) AS dauer_sum
            FROM sendungen {where}
            GROUP BY sender, genre, stunde
        """, conn, params=params)
    return df


def lade_tagesschau(tage: int | None = 30) -> pd.DataFrame:
    init_db()
    if tage is None:
        with get_conn() as conn:
            return pd.read_sql_query(
                "SELECT * FROM tagesschau_artikel", conn
            )
    cutoff_str = date.fromordinal(date.today().toordinal() - tage).isoformat()
    with get_conn() as conn:
        df = pd.read_sql_query(
            "SELECT * FROM tagesschau_artikel WHERE datum >= ?",
            conn, params=[cutoff_str]
        )
    return df


def db_statistik() -> dict:
    init_db()
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM sendungen").fetchone()[0]
        ts_total = conn.execute(
            "SELECT COUNT(*) FROM tagesschau_artikel").fetchone()[0]
        datum_min = conn.execute(
            "SELECT MIN(datum) FROM sendungen").fetchone()[0]
        datum_max = conn.execute(
            "SELECT MAX(datum) FROM sendungen").fetchone()[0]
        letzter_import = conn.execute(
            "SELECT MAX(zeitpunkt) FROM import_log").fetchone()[0]
    return {
        "sendungen_gesamt": total,
        "tagesschau_artikel": ts_total,
        "datum_von":          datum_min or "-",
        "datum_bis":          datum_max or "-",
        "letzter_import":     letzter_import or "-",
    }
