"""
Dauerschleifen-Analyse: ÖRR Programm
======================================
Erkennt und visualisiert Wiederholungen, Endlosschleifen und
recycelte Inhalte im ARD/ZDF-Programm.

Methoden:
  1. Exakte Titelwiederholungen (gleiche Sendung, mehrfach ausgestrahlt)
  2. Fuzzy-Matching: Ähnliche Titel/Beschreibungen (leicht abgewandelte Inhalte)
  3. Themen-Zyklen: Wie oft wird dasselbe Thema innerhalb X Tagen aufgegriffen?
  4. Gäste-Loops: Dieselben Personen immer wieder in Talkshows
  5. "Zombie-Sendungen": Formate, die seit Jahrzehnten laufen
  6. Sendezeit-Anteil von Wiederholungen vs. Erstausstrahlungen

pip install requests pandas matplotlib seaborn rapidfuzz
"""

import os
import re
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import seaborn as sns

from daten_laden import lade_alle_daten

OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)
CACHE = os.path.join(OUTPUT_DIR, "rohdaten.csv")

DAYS_BACK = 60  # Längerer Zeitraum für Wiederholungs-Erkennung

# Schwellwert für Ähnlichkeit (0.0 - 1.0)
SIMILARITY_THRESHOLD = 0.82

# Bekannte Langzeitformate (Jahr der Erstausstrahlung)
ZOMBIE_SENDUNGEN = {
    "Tagesschau":           1952,
    "Tatort":               1970,
    "Sportschau":           1961,
    "heute":                1963,
    "heute-journal":        1978,
    "Tagesthemen":          1978,
    "Brennpunkt":           1963,
    "Sturm der Liebe":      2005,
    "Rote Rosen":           2006,
    "Verbotene Liebe":      1995,
    "Lindenstraße":         1985,
    "Rosenheim-Cops":       2002,
    "SOKO München":         1978,
    "SOKO Leipzig":         2001,
    "SOKO Stuttgart":       2009,
    "Aktenzeichen XY":      1967,
    "Wetten dass":          1981,
    "Sendung mit der Maus": 1971,
    "Polizeiruf 110":       1971,
    "Ein Fall für zwei":    1981,
    "Der Alte":             1977,
    "Derrick":              1974,
    "Schwarzwaldklinik":    1985,
    "Landarzt":             1987,
    "Forsthaus Falkenau":   1989,
}

# Erwartete "natürliche" Themenzyklen in Tagen
THEMA_ZYKLEN = {
    "Migration":    7,   # Wird erfahrungsgemäß alle ~7 Tage neu aufgegriffen
    "Klima":        10,
    "Wirtschaft":   5,
    "Ukraine":      3,
    "Gesundheit":   14,
    "Rente":        21,
    "Wohnungsnot":  14,
}

THEMA_KEYWORDS = {
    "Migration":   ["migration", "flüchtling", "asyl", "einwanderung", "grenze"],
    "Klima":       ["klima", "co2", "erneuerbar", "nachhaltigkeit", "umwelt"],
    "Wirtschaft":  ["wirtschaft", "inflation", "rezession", "schulden", "haushalt"],
    "Ukraine":     ["ukraine", "russland", "krieg", "nato", "waffen"],
    "Gesundheit":  ["gesundheit", "krankenhaus", "pflege", "arzt"],
    "Rente":       ["rente", "altersvorsorge", "rentenversicherung"],
    "Wohnungsnot": ["wohnen", "miete", "wohnungsnot", "immobilien"],
}


# ---------------------------------------------------------------------------
# Datenbeschaffung
# ---------------------------------------------------------------------------

def load_data() -> pd.DataFrame:
    return lade_alle_daten(tage=DAYS_BACK, cache_pfad=CACHE)


# ---------------------------------------------------------------------------
# 1. Exakte Titelwiederholungen
# ---------------------------------------------------------------------------

def analyse_wiederholungen(df: pd.DataFrame) -> pd.DataFrame:
    """
    Findet Sendungen, die exakt denselben Titel mehr als X-mal
    im Analysezeitraum ausgestrahlt wurden.
    """
    df = df.copy()
    df["titel_clean"] = df["titel"].str.strip().str.lower()

    counts = (
        df.groupby(["sender", "titel_clean"])
        .agg(
            ausstrahlungen=("datum", "count"),
            erste_ausstrahlung=("datum", "min"),
            letzte_ausstrahlung=("datum", "max"),
            originaltitel=("titel", "first"),
        )
        .reset_index()
        .sort_values("ausstrahlungen", ascending=False)
    )

    # Nur echte Wiederholungen (> 1x im Zeitraum)
    wiederholungen = counts[counts["ausstrahlungen"] > 3].copy()
    wiederholungen["wdh_pro_woche"] = (
        wiederholungen["ausstrahlungen"] / (DAYS_BACK / 7)
    ).round(2)

    return wiederholungen


def plot_top_wiederholungen(wdh_df: pd.DataFrame):
    if wdh_df.empty:
        print("  [INFO] Keine Wiederholungsdaten.")
        return

    top = wdh_df.head(20)
    fig, ax = plt.subplots(figsize=(12, 7))
    bars = ax.barh(
        top["originaltitel"] + " (" + top["sender"] + ")",
        top["ausstrahlungen"],
        color="#C62828", edgecolor="white"
    )
    ax.bar_label(bars, labels=[f"{v}x" for v in top["ausstrahlungen"]],
                 padding=3, fontsize=9)
    ax.set_xlabel(f"Ausstrahlungen in {DAYS_BACK} Tagen")
    ax.set_title(f"Top-Wiederholungen ARD/ZDF\n(letzte {DAYS_BACK} Tage)",
                 fontsize=13)
    ax.invert_yaxis()
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "12_top_wiederholungen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 2. Wiederholungs-Anteil gesamt
# ---------------------------------------------------------------------------

def plot_wdh_anteil(df: pd.DataFrame, wdh_df: pd.DataFrame):
    """
    Kuchendiagramm: Wieviel % des Programms sind Wiederholungen?
    """
    wdh_titel = set(wdh_df["titel_clean"].str.lower())
    df = df.copy()
    df["titel_clean"] = df["titel"].str.strip().str.lower()
    df["dauer_min"] = pd.to_numeric(df.get("dauer_min", 30),
                                    errors="coerce").fillna(30)

    df["ist_wdh_format"] = df["titel_clean"].isin(wdh_titel)

    # Zusätzlich: "ist_wdh"-Flag von API nutzen falls vorhanden
    if "ist_wdh" in df.columns:
        df["ist_wdh_api"] = df["ist_wdh"].astype(str).str.lower().isin(
            ["true", "1", "yes"])
        df["ist_wdh_format"] = df["ist_wdh_format"] | df["ist_wdh_api"]

    erst = df[~df["ist_wdh_format"]]["dauer_min"].sum()
    wdh  = df[ df["ist_wdh_format"]]["dauer_min"].sum()
    total = erst + wdh

    if total == 0:
        return

    fig, ax = plt.subplots(figsize=(7, 7))
    wedges, texts, autotexts = ax.pie(
        [erst, wdh],
        labels=["Erstausstrahlungen / Unikate", "Wiederholungen / Dauerformate"],
        autopct="%1.1f%%",
        colors=["#1565C0", "#C62828"],
        startangle=90,
        wedgeprops={"edgecolor": "white", "linewidth": 2},
    )
    for at in autotexts:
        at.set_fontsize(13)
        at.set_fontweight("bold")
    ax.set_title(
        f"Programmstruktur ARD/ZDF\n"
        f"({total/60:.0f} Sendestunden, letzte {DAYS_BACK} Tage)",
        fontsize=13
    )
    path = os.path.join(OUTPUT_DIR, "13_wdh_anteil_gesamt.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 3. Themen-Zyklen: Wie oft kommt dasselbe Thema wieder?
# ---------------------------------------------------------------------------

def analyse_themenzyklen(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """
    Erstellt für jedes Thema eine Zeitreihe der täglichen Erwähnungen.
    """
    text_cols = ["titel", "untertitel", "beschreibung"]
    results = {}

    for thema, keywords in THEMA_KEYWORDS.items():
        daily = defaultdict(int)
        for _, row in df.iterrows():
            text = " ".join(str(row.get(c, "")) for c in text_cols).lower()
            if any(kw in text for kw in keywords):
                daily[str(row.get("datum", ""))] += 1

        if daily:
            ts = (
                pd.DataFrame(list(daily.items()), columns=["datum", "n"])
                .sort_values("datum")
            )
            ts["datum"] = pd.to_datetime(ts["datum"], errors="coerce")
            ts = ts.dropna(subset=["datum"])
            results[thema] = ts

    return results


def plot_themenzyklen(thema_ts: dict[str, pd.DataFrame]):
    if not thema_ts:
        return

    n = len(thema_ts)
    cols = 2
    rows = (n + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(14, rows * 3))
    axes_flat = axes.flatten() if n > 1 else [axes]

    for ax, (thema, ts) in zip(axes_flat, thema_ts.items()):
        if ts.empty:
            continue
        ax.fill_between(ts["datum"], ts["n"], alpha=0.4, color="#1565C0")
        ax.plot(ts["datum"], ts["n"], color="#1565C0", linewidth=1.5)

        # Gleitenden Durchschnitt
        if len(ts) >= 7:
            ts["rolling"] = ts["n"].rolling(7, center=True).mean()
            ax.plot(ts["datum"], ts["rolling"], color="#C62828",
                    linewidth=2, linestyle="--", label="7-Tage-Schnitt")
            ax.legend(fontsize=8)

        ax.set_title(thema, fontsize=10, fontweight="bold")
        ax.set_ylabel("Sendungen/Tag")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=0))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha="right",
                 fontsize=7)

        # Spitzen annotieren
        max_idx = ts["n"].idxmax()
        max_val = ts["n"].max()
        max_date = ts.loc[max_idx, "datum"]
        if max_val > 0:
            ax.annotate(f"Peak: {max_val}",
                        xy=(max_date, max_val),
                        xytext=(10, 5), textcoords="offset points",
                        fontsize=7, color="#C62828",
                        arrowprops={"arrowstyle": "->", "color": "#C62828"})

    # Leere Axes ausblenden
    for ax in axes_flat[len(thema_ts):]:
        ax.set_visible(False)

    plt.suptitle("Themen-Zyklen im ÖRR-Programm\n"
                 "(Wie oft wird dasselbe Thema wiedergekäut?)",
                 fontsize=13, fontweight="bold")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "14_themenzyklen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 4. Zombie-Sendungen: Langzeitformate visualisieren
# ---------------------------------------------------------------------------

def plot_zombie_sendungen(df: pd.DataFrame):
    """
    Zeigt wie lange bekannte Formate schon laufen und wie präsent
    sie im aktuellen Programm noch sind.
    """
    aktuelles_jahr = date.today().year
    zombie_data = []

    for sendung, start_jahr in ZOMBIE_SENDUNGEN.items():
        alter = aktuelles_jahr - start_jahr
        # Im aktuellen Datensatz zählen
        count = df["titel"].str.contains(
            sendung.split()[0], case=False, na=False
        ).sum()
        zombie_data.append({
            "sendung":       sendung,
            "erstausstrahlung": start_jahr,
            "alter_jahre":   alter,
            "sendungen_aktuell": count,
        })

    zdf_result = pd.DataFrame(zombie_data).sort_values(
        "alter_jahre", ascending=False
    )

    fig, ax = plt.subplots(figsize=(12, 8))
    scatter = ax.scatter(
        zdf_result["alter_jahre"],
        zdf_result["sendungen_aktuell"],
        s=zdf_result["alter_jahre"] * 5,
        c=zdf_result["alter_jahre"],
        cmap="Reds",
        alpha=0.8,
        edgecolors="white",
        linewidths=0.5,
    )

    # Labels für bedeutende Punkte
    for _, row in zdf_result.iterrows():
        if row["sendungen_aktuell"] > 0 or row["alter_jahre"] > 30:
            ax.annotate(
                f"{row['sendung']}\n({row['erstausstrahlung']})",
                xy=(row["alter_jahre"], row["sendungen_aktuell"]),
                xytext=(5, 5), textcoords="offset points",
                fontsize=7, color="#333333",
            )

    plt.colorbar(scatter, ax=ax, label="Alter des Formats (Jahre)")
    ax.set_xlabel("Alter des Formats (Jahre)")
    ax.set_ylabel(f"Sendungen im Datensatz (letzte {DAYS_BACK} Tage)")
    ax.set_title("'Zombie-Sendungen': Wie alt sind die ÖRR-Dauerformate?",
                 fontsize=13)
    ax.axvline(20, color="orange", linestyle="--", alpha=0.5,
               label="20 Jahre Grenze")
    ax.axvline(40, color="red", linestyle="--", alpha=0.5,
               label="40 Jahre Grenze")
    ax.legend()
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "15_zombie_sendungen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")
    return zdf_result


# ---------------------------------------------------------------------------
# 5. Gäste-Loops in Talkshows
# ---------------------------------------------------------------------------

GAESTE_SCHLUESSEL = [
    "Friedrich Merz", "Robert Habeck", "Annalena Baerbock", "Karl Lauterbach",
    "Christian Lindner", "Olaf Scholz", "Lars Klingbeil", "Alice Weidel",
    "Sahra Wagenknecht", "Markus Söder", "Jens Spahn", "Kevin Kühnert",
]

def analyse_gaeste_loops(df: pd.DataFrame) -> pd.DataFrame:
    """
    Zählt wie oft dieselben Gäste innerhalb des Zeitraums erwähnt werden.
    """
    text_cols = ["titel", "untertitel", "beschreibung"]
    records = []

    for _, row in df.iterrows():
        combined = " ".join(str(row.get(c, "")) for c in text_cols)
        for name in GAESTE_SCHLUESSEL:
            if name.lower() in combined.lower():
                records.append({
                    "name":  name,
                    "datum": str(row.get("datum", "")),
                    "show":  str(row.get("titel", "")),
                })

    if not records:
        return pd.DataFrame()

    df_gaeste = pd.DataFrame(records)
    df_gaeste["datum"] = pd.to_datetime(df_gaeste["datum"], errors="coerce")

    # Abstände zwischen Auftritten berechnen
    ergebnis = []
    for name, gruppe in df_gaeste.groupby("name"):
        daten = sorted(gruppe["datum"].dropna().tolist())
        auftritte = len(daten)
        if len(daten) >= 2:
            abstaende = [(daten[i+1] - daten[i]).days
                         for i in range(len(daten)-1)]
            avg_abstand = np.mean(abstaende)
            min_abstand = min(abstaende)
        else:
            avg_abstand = None
            min_abstand = None
        ergebnis.append({
            "name":           name,
            "auftritte":      auftritte,
            "avg_abstand_tage": round(avg_abstand, 1) if avg_abstand else None,
            "min_abstand_tage": min_abstand,
        })

    result = (
        pd.DataFrame(ergebnis)
        .sort_values("auftritte", ascending=False)
    )
    return result


def plot_gaeste_loops(gaeste_df: pd.DataFrame):
    if gaeste_df.empty:
        return

    top = gaeste_df[gaeste_df["auftritte"] > 0].head(15)

    fig, axes = plt.subplots(1, 2, figsize=(16, 6))

    # Plot A: Auftritte
    ax = axes[0]
    bars = ax.barh(top["name"], top["auftritte"],
                   color="#1565C0", edgecolor="white")
    ax.bar_label(bars, labels=[f"{v}x" for v in top["auftritte"]],
                 padding=3, fontsize=9)
    ax.set_xlabel("Auftritte im Zeitraum")
    ax.set_title(f"Häufigste Gäste in ÖRR-Sendungen\n(letzte {DAYS_BACK} Tage)",
                 fontsize=12)
    ax.invert_yaxis()

    # Plot B: Durchschnittlicher Abstand
    top_abstand = top.dropna(subset=["avg_abstand_tage"]).head(12)
    ax2 = axes[1]
    colors = ["#C62828" if d < 7 else "#FFA726" if d < 14 else "#2E7D32"
              for d in top_abstand["avg_abstand_tage"]]
    bars2 = ax2.barh(top_abstand["name"],
                     top_abstand["avg_abstand_tage"],
                     color=colors, edgecolor="white")
    ax2.bar_label(bars2, labels=[f"{v:.1f} Tage"
                                 for v in top_abstand["avg_abstand_tage"]],
                  padding=3, fontsize=9)
    ax2.axvline(7, color="orange", linestyle="--",
                label="7-Tage-Grenze (1x/Woche)")
    ax2.axvline(14, color="green", linestyle="--",
                label="14-Tage-Grenze (2x/Monat)")
    ax2.set_xlabel("Ø Tage zwischen Auftritten")
    ax2.set_title("Gäste-Rotationsgeschwindigkeit\n(je kürzer, desto mehr Loop)",
                  fontsize=12)
    ax2.invert_yaxis()
    ax2.legend(fontsize=8)

    plt.suptitle("ÖRR Talk-Show Gäste-Loop-Analyse", fontsize=14,
                 fontweight="bold")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "16_gaeste_loops.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 6. Fuzzy-Matching: Inhaltlich ähnliche Sendungen
# ---------------------------------------------------------------------------

def finde_aehnliche_sendungen(df: pd.DataFrame,
                               threshold: float = SIMILARITY_THRESHOLD,
                               max_compare: int = 500) -> pd.DataFrame:
    """
    Findet Sendungspaare mit sehr ähnlichen Beschreibungen (recycelter Inhalt).
    Begrenzt auf max_compare Sendungen für Performance.
    """
    print(f"  Fuzzy-Matching (threshold={threshold})...")
    beschreibungen = df[
        df["beschreibung"].notna() &
        (df["beschreibung"].str.len() > 50)
    ][["titel", "datum", "beschreibung"]].head(max_compare)

    records = []
    texts = beschreibungen["beschreibung"].tolist()
    titles = beschreibungen["titel"].tolist()
    dates  = beschreibungen["datum"].tolist()

    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            # Schnell-Check: Wenn Titel gleich, überspringen (bereits erfasst)
            if str(titles[i]).lower() == str(titles[j]).lower():
                continue
            sim = SequenceMatcher(None, texts[i][:300], texts[j][:300]).ratio()
            if sim >= threshold:
                records.append({
                    "titel_1":   titles[i],
                    "datum_1":   dates[i],
                    "titel_2":   titles[j],
                    "datum_2":   dates[j],
                    "ähnlichkeit": round(sim, 3),
                })

    if not records:
        return pd.DataFrame()

    return (
        pd.DataFrame(records)
        .sort_values("ähnlichkeit", ascending=False)
        .head(30)
    )


def plot_aehnliche_sendungen(sim_df: pd.DataFrame):
    if sim_df.empty:
        print("  [INFO] Keine sehr ähnlichen Sendungen gefunden.")
        return

    fig, ax = plt.subplots(figsize=(12, max(4, len(sim_df) * 0.35)))
    labels = [
        f"{r['titel_1']} ({r['datum_1'][:10]})\n↔ {r['titel_2']} ({r['datum_2'][:10]})"
        for _, r in sim_df.iterrows()
    ]
    colors = ["#C62828" if s > 0.95 else "#FF7043" if s > 0.9 else "#FFA726"
              for s in sim_df["ähnlichkeit"]]
    ax.barh(range(len(sim_df)), sim_df["ähnlichkeit"],
            color=colors, edgecolor="white")
    ax.set_yticks(range(len(sim_df)))
    ax.set_yticklabels(labels, fontsize=7)
    ax.set_xlim(SIMILARITY_THRESHOLD - 0.05, 1.0)
    ax.axvline(0.95, color="red", linestyle="--", alpha=0.5,
               label="0.95 = fast identisch")
    ax.set_xlabel("Ähnlichkeit (0 = komplett anders, 1 = identisch)")
    ax.set_title("Recycelter Inhalt: Sehr ähnliche Sendungsbeschreibungen",
                 fontsize=12)
    ax.invert_yaxis()
    ax.legend(fontsize=8)
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "17_aehnliche_sendungen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 7. Gesamtbericht
# ---------------------------------------------------------------------------

def export_dauerschleifen_bericht(wdh_df: pd.DataFrame,
                                   zombie_df: pd.DataFrame,
                                   gaeste_df: pd.DataFrame,
                                   thema_ts: dict):
    path = os.path.join(OUTPUT_DIR, "dauerschleifen_bericht.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("=== ÖRR Dauerschleifen-Analyse ===\n\n")

        f.write(f"Analysezeitraum: letzte {DAYS_BACK} Tage\n\n")

        f.write("--- Top-Wiederholungsformate ---\n")
        if not wdh_df.empty:
            f.write(wdh_df[["originaltitel", "sender", "ausstrahlungen",
                             "wdh_pro_woche"]].head(15).to_string(index=False))
        f.write("\n\n")

        f.write("--- Zombie-Sendungen im aktuellen Programm ---\n")
        if not zombie_df.empty:
            aktiv = zombie_df[zombie_df["sendungen_aktuell"] > 0]
            f.write(aktiv[["sendung", "erstausstrahlung", "alter_jahre",
                            "sendungen_aktuell"]].to_string(index=False))
        f.write("\n\n")

        f.write("--- Gäste-Loops ---\n")
        if not gaeste_df.empty:
            f.write(gaeste_df.head(15).to_string(index=False))
            heavy = gaeste_df[gaeste_df["min_abstand_tage"].notna() &
                              (gaeste_df["min_abstand_tage"] < 5)]
            if not heavy.empty:
                f.write(f"\n\nGäste mit < 5 Tagen Mindestabstand zwischen Auftritten:\n")
                f.write(heavy["name"].tolist().__str__())
        f.write("\n\n")

        f.write("--- Themen-Frequenz (Sendungen/Tag im Peak) ---\n")
        for thema, ts in thema_ts.items():
            if not ts.empty:
                peak = ts["n"].max()
                avg  = ts["n"].mean()
                f.write(f"  {thema}: Peak={peak}, Ø={avg:.1f}/Tag\n")

    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("ÖRR Dauerschleifen-Analyse")
    print("=" * 60)

    print(f"\n[1/7] Lade Programmdaten ({DAYS_BACK} Tage)...")
    df = load_data()
    if df.empty:
        print("[FEHLER] Keine Daten verfügbar.")
        return
    print(f"  {len(df)} Sendungen geladen.")

    print("\n[2/7] Analysiere Titelwiederholungen...")
    wdh_df = analyse_wiederholungen(df)
    print(f"  {len(wdh_df)} Formate mit > 3 Ausstrahlungen gefunden.")
    if not wdh_df.empty:
        print(wdh_df[["originaltitel", "sender", "ausstrahlungen",
                       "wdh_pro_woche"]].head(10).to_string(index=False))
    plot_top_wiederholungen(wdh_df)

    print("\n[3/7] Berechne Wiederholungsanteil...")
    plot_wdh_anteil(df, wdh_df)

    print("\n[4/7] Analysiere Themen-Zyklen...")
    thema_ts = analyse_themenzyklen(df)
    for thema, ts in thema_ts.items():
        if not ts.empty:
            print(f"  {thema}: {len(ts)} Tage mit Nennungen, "
                  f"Peak: {ts['n'].max()} Sendungen/Tag")
    plot_themenzyklen(thema_ts)

    print("\n[5/7] Identifiziere Zombie-Sendungen...")
    zombie_df = plot_zombie_sendungen(df)
    aktiv = zombie_df[zombie_df["sendungen_aktuell"] > 0]
    if not aktiv.empty:
        print(aktiv[["sendung", "erstausstrahlung", "alter_jahre",
                      "sendungen_aktuell"]].to_string(index=False))

    print("\n[6/7] Analysiere Gäste-Loops...")
    gaeste_df = analyse_gaeste_loops(df)
    if not gaeste_df.empty:
        print(gaeste_df.head(10).to_string(index=False))
        plot_gaeste_loops(gaeste_df)

    print("\n[7/7] Fuzzy-Matching ähnlicher Inhalte...")
    sim_df = finde_aehnliche_sendungen(df)
    if not sim_df.empty:
        print(f"  {len(sim_df)} ähnliche Sendungspaare gefunden.")
        print(sim_df.head(5).to_string(index=False))
        plot_aehnliche_sendungen(sim_df)

    export_dauerschleifen_bericht(wdh_df, zombie_df, gaeste_df, thema_ts)

    print("\n" + "=" * 60)
    print(f"Fertig. Ausgabe in: {os.path.abspath(OUTPUT_DIR)}/")
    print("=" * 60)


if __name__ == "__main__":
    main()
