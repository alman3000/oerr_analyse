"""
Zielgruppen-Analyse: ÖRR Programm
==================================
Zeigt, für welche Alters-/Zielgruppen das ARD/ZDF-Programm gemacht ist –
und wie weit das von der tatsächlichen Bevölkerungsverteilung abweicht.

Methoden:
  1. Genre-Klassifikation der Sendungen -> Altersgruppen-Mapping
  2. Sendezeit-Analyse (wann läuft was)
  3. Vergleich mit Bevölkerungsstruktur Deutschland
  4. Sprache/Komplexität der Beschreibungen als Proxy für Bildungsgrad
  5. Visualisierung der Schieflage

pip install requests pandas matplotlib seaborn scipy
"""

import os
import re
from collections import defaultdict
from datetime import date

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
import seaborn as sns

from daten_laden import lade_alle_daten

OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)
DAYS_BACK = 30
CACHE = os.path.join(OUTPUT_DIR, "rohdaten.csv")

# ---------------------------------------------------------------------------
# Bevölkerungsstruktur Deutschland (Destatis 2023, gerundet)
# Anteil an Gesamtbevölkerung in %
# ---------------------------------------------------------------------------
BEVOELKERUNG = {
    "Kinder/Jugendliche (0-17)":  18.0,
    "Junge Erwachsene (18-34)":   19.0,
    "Mittleres Alter (35-49)":    19.5,
    "Best Ager (50-64)":          21.5,
    "Senioren (65+)":             22.0,
}

# ---------------------------------------------------------------------------
# Genre -> Primäre Zielgruppe
# Basierend auf AGF/GfK-Mediathek-Daten und ÖRR-Eigencharakterisierung
# ---------------------------------------------------------------------------
GENRE_ZIELGRUPPE: dict[str, str] = {
    # Kinder-/Jugendprogramm
    "Kindersendung":          "Kinder/Jugendliche (0-17)",
    "Kinderfilm":             "Kinder/Jugendliche (0-17)",
    "Zeichentrick":           "Kinder/Jugendliche (0-17)",
    "Kinderserien":           "Kinder/Jugendliche (0-17)",
    "Animation":              "Kinder/Jugendliche (0-17)",

    # Junge Erwachsene
    "Comedy":                 "Junge Erwachsene (18-34)",
    "Late Night":             "Junge Erwachsene (18-34)",
    "Musiksendung":           "Junge Erwachsene (18-34)",
    "Reality":                "Junge Erwachsene (18-34)",
    "Spielshow":              "Junge Erwachsene (18-34)",

    # Breite Mitte
    "Magazin":                "Mittleres Alter (35-49)",
    "Doku":                   "Mittleres Alter (35-49)",
    "Dokumentation":          "Mittleres Alter (35-49)",
    "Reportage":              "Mittleres Alter (35-49)",
    "Nachrichten":            "Mittleres Alter (35-49)",
    "Sport":                  "Mittleres Alter (35-49)",

    # 50+
    "Heimatfilm":             "Best Ager (50-64)",
    "Vorabend-Serie":         "Best Ager (50-64)",
    "Krimi":                  "Best Ager (50-64)",
    "Fernsehfilm":            "Best Ager (50-64)",
    "Spielfilm":              "Best Ager (50-64)",
    "Unterhaltung":           "Best Ager (50-64)",
    "Show":                   "Best Ager (50-64)",

    # Senioren
    "Volksmusik":             "Senioren (65+)",
    "Schlager":               "Senioren (65+)",
    "Gottesdienst":           "Senioren (65+)",
    "Klassik":                "Senioren (65+)",
    "Ratgeber":               "Senioren (65+)",
    "Gesundheit":             "Senioren (65+)",
    "Landfrauen":             "Senioren (65+)",
    "Talk":                   "Senioren (65+)",
}

# Keyword-basierte Zielgruppen-Erkennung (Titel/Beschreibung)
ZIELGRUPPE_KEYWORDS: dict[str, list[str]] = {
    "Kinder/Jugendliche (0-17)": [
        "sendung mit der maus", "sesamstraße", "kika", "kindernachrichten",
        "logo!", "kinder", "jugend", "cartoon", "zeichentrick", "wickie",
        "biene maja", "anne und moritz", "lauras stern",
    ],
    "Junge Erwachsene (18-34)": [
        "funk", "late night", "comedy", "satire", "zdf neo", "one",
        "jung", "startup", "festival", "gaming", "esport", "heute-show",
        "böhmermann", "chez krömer",
    ],
    "Mittleres Alter (35-49)": [
        "panorama", "monitor", "report", "kontraste", "plusminus",
        "wiso", "stern tv", "doku", "reportage", "investigativ",
        "wirtschaft", "wissenschaft", "technology",
    ],
    "Best Ager (50-64)": [
        "tatort", "polizeiruf", "krimi", "heimat", "vorabend",
        "rote rosen", "sturm der liebe", "verbotene liebe",
        "lindenstraße", "inga lindström", "ellen",
    ],
    "Senioren (65+)": [
        "volksmusik", "schlager", "gottesdienst", "kirche", "messe",
        "landpartie", "landlust", "landfrauen", "bayerisches",
        "liebling kreuzberg", "schwarzwaldklinik", "derrick",
        "aktenzeichen", "lotto", "rentnercops",
    ],
}

# Hauptsendezeiten und ihre typischen Zielgruppen
SENDEZEIT_PROFIL = {
    (6, 9):   "Kinder/Jugendliche (0-17)",   # Morgen: KiKa
    (9, 12):  "Senioren (65+)",               # Vormittag: Wiederholungen, Ratgeber
    (12, 15): "Best Ager (50-64)",            # Mittagsmagazin, Vorabend-Serie
    (15, 17): "Kinder/Jugendliche (0-17)",    # Nachmittag: KiKa-Zeit
    (17, 20): "Best Ager (50-64)",            # Vorabend
    (20, 22): "Senioren (65+)",               # Primetime: Krimis, Spielfilme
    (22, 24): "Mittleres Alter (35-49)",      # Spätabend: Dokus, Talk
    (0,  6):  "Junge Erwachsene (18-34)",     # Nacht: Wiederholungen, Neo
}


def load_data(days: int = DAYS_BACK) -> pd.DataFrame:
    return lade_alle_daten(tage=days, cache_pfad=CACHE)


# ---------------------------------------------------------------------------
# Klassifikation: Zielgruppe pro Sendung bestimmen
# ---------------------------------------------------------------------------

def bestimme_zielgruppe(row: pd.Series) -> str:
    """Bestimmt die primäre Zielgruppe einer Sendung."""
    text = " ".join([
        str(row.get("titel", "")),
        str(row.get("untertitel", "")),
        str(row.get("beschreibung", "")),
        str(row.get("genre", "")),
    ]).lower()

    # 1. Keyword-basiert (präziser)
    for gruppe, keywords in ZIELGRUPPE_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return gruppe

    # 2. Genre-basiert
    genre = str(row.get("genre", "")).strip()
    for g, gruppe in GENRE_ZIELGRUPPE.items():
        if g.lower() in genre.lower():
            return gruppe

    # 3. Sendezeit-basiert (Fallback)
    stunde = row.get("stunde", -1)
    if stunde >= 0:
        for (h_start, h_end), gruppe in SENDEZEIT_PROFIL.items():
            if h_start <= stunde < h_end:
                return gruppe

    return "Unbekannt"


# ---------------------------------------------------------------------------
# Analyse: Sendezeit in Minuten pro Zielgruppe
# ---------------------------------------------------------------------------

def analyse_zielgruppen(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "dauer_min" not in df.columns:
        df["dauer_min"] = 30

    df["zielgruppe"] = df.apply(bestimme_zielgruppe, axis=1)
    df["dauer_min"] = pd.to_numeric(df["dauer_min"], errors="coerce").fillna(30)

    ergebnis = (
        df.groupby("zielgruppe")["dauer_min"]
        .sum()
        .reset_index(name="minuten")
        .sort_values("minuten", ascending=False)
    )
    ergebnis["stunden"] = (ergebnis["minuten"] / 60).round(1)
    ergebnis["anteil_%"] = (ergebnis["minuten"] / ergebnis["minuten"].sum() * 100).round(1)
    return ergebnis, df


# ---------------------------------------------------------------------------
# Analyse: Stundenprofil pro Zielgruppe (Heatmap)
# ---------------------------------------------------------------------------

def stunden_heatmap(df: pd.DataFrame):
    df = df[df["stunde"] >= 0].copy()
    pivot = (
        df.groupby(["stunde", "zielgruppe"])
        .size()
        .reset_index(name="sendungen")
        .pivot(index="stunde", columns="zielgruppe", values="sendungen")
        .fillna(0)
    )
    # Stunden 0-23 sicherstellen
    pivot = pivot.reindex(range(24), fill_value=0)

    fig, ax = plt.subplots(figsize=(14, 6))
    sns.heatmap(
        pivot.T, annot=True, fmt=".0f", cmap="YlOrRd",
        linewidths=0.5, ax=ax, cbar_kws={"label": "Anzahl Sendungen"}
    )
    ax.set_title("Sendungen pro Stunde und Zielgruppe (ARD/ZDF)", fontsize=13)
    ax.set_xlabel("Stunde des Tages")
    ax.set_ylabel("")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "07_zielgruppe_heatmap.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Visualisierung: Programm vs. Bevölkerung (Kernaussage)
# ---------------------------------------------------------------------------

def plot_programm_vs_bevoelkerung(zg_df: pd.DataFrame):
    """
    Kernplot: Zeigt die Diskrepanz zwischen Programmanteil und
    Bevölkerungsanteil je Altersgruppe.
    """
    # Bevölkerungs-DataFrame
    bev_df = pd.DataFrame(
        list(BEVOELKERUNG.items()), columns=["zielgruppe", "bev_%"]
    )

    # Merge
    merged = pd.merge(
        zg_df[["zielgruppe", "anteil_%"]],
        bev_df,
        on="zielgruppe",
        how="outer"
    ).fillna(0)
    merged = merged[merged["zielgruppe"] != "Unbekannt"]
    merged["differenz_%"] = merged["anteil_%"] - merged["bev_%"]
    merged = merged.sort_values("differenz_%", ascending=True)

    fig, axes = plt.subplots(1, 2, figsize=(16, 6))

    # Plot A: Grouped Bar
    x = np.arange(len(merged))
    w = 0.35
    ax = axes[0]
    b1 = ax.bar(x - w/2, merged["anteil_%"], w,
                label="Programmanteil (%)", color="#1565C0", alpha=0.85)
    b2 = ax.bar(x + w/2, merged["bev_%"], w,
                label="Bevölkerungsanteil (%)", color="#E65100", alpha=0.85)
    ax.bar_label(b1, fmt="%.1f%%", padding=2, fontsize=8)
    ax.bar_label(b2, fmt="%.1f%%", padding=2, fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels(merged["zielgruppe"], rotation=25, ha="right", fontsize=9)
    ax.set_ylabel("Anteil %")
    ax.set_title("Programm- vs. Bevölkerungsanteil\nARD/ZDF", fontsize=12)
    ax.legend()
    ax.set_ylim(0, max(merged[["anteil_%", "bev_%"]].max()) * 1.25)

    # Plot B: Differenz (Über-/Unterrepräsentation)
    ax2 = axes[1]
    colors = ["#C62828" if d > 0 else "#1B5E20" for d in merged["differenz_%"]]
    bars = ax2.barh(merged["zielgruppe"], merged["differenz_%"],
                    color=colors, edgecolor="white")
    ax2.axvline(0, color="black", linewidth=0.8)
    ax2.bar_label(bars, fmt="%.1f pp", padding=3, fontsize=9)
    ax2.set_title("Über-/Unterrepräsentation\n(Programm minus Bevölkerung)",
                  fontsize=12)
    ax2.set_xlabel("Prozentpunkte")

    overrep = merged[merged["differenz_%"] > 2]
    underrep = merged[merged["differenz_%"] < -2]
    note = ""
    if not overrep.empty:
        note += f"Überrepräsentiert: {', '.join(overrep['zielgruppe'].tolist())}\n"
    if not underrep.empty:
        note += f"Unterrepräsentiert: {', '.join(underrep['zielgruppe'].tolist())}"
    if note:
        fig.text(0.5, -0.02, note, ha="center", fontsize=9,
                 color="#555555", style="italic")

    plt.suptitle("ÖRR-Programm vs. Gesellschaft: Wer wird bedient?",
                 fontsize=14, fontweight="bold", y=1.02)
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "08_programm_vs_bevoelkerung.png")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  -> {path}")
    return merged


# ---------------------------------------------------------------------------
# Analyse: Sendezeit-Profil im Tagesverlauf
# ---------------------------------------------------------------------------

def plot_tagesverlauf(df: pd.DataFrame):
    """Zeigt wann welche Zielgruppe bedient wird (gestapeltes Flächendiagramm)."""
    df_h = df[df["stunde"] >= 0].copy()

    pivot = (
        df_h.groupby(["stunde", "zielgruppe"])
        .size()
        .reset_index(name="n")
        .pivot(index="stunde", columns="zielgruppe", values="n")
        .fillna(0)
        .reindex(range(24), fill_value=0)
    )

    # Sortierung für schönere Darstellung
    col_order = [c for c in [
        "Kinder/Jugendliche (0-17)", "Junge Erwachsene (18-34)",
        "Mittleres Alter (35-49)", "Best Ager (50-64)", "Senioren (65+)",
        "Unbekannt"
    ] if c in pivot.columns]
    pivot = pivot[col_order]

    colors = ["#66BB6A", "#42A5F5", "#FFA726", "#EF5350", "#AB47BC", "#BDBDBD"]

    fig, ax = plt.subplots(figsize=(14, 5))
    pivot.plot.area(ax=ax, color=colors[:len(pivot.columns)], alpha=0.8)
    ax.set_title("Tagesverlauf: Für welche Zielgruppe läuft was? (ARD/ZDF)",
                 fontsize=13)
    ax.set_xlabel("Uhrzeit (Stunde)")
    ax.set_ylabel("Anzahl Sendungen")
    ax.set_xticks(range(0, 24))
    ax.set_xticklabels([f"{h}:00" for h in range(24)], rotation=45, ha="right")
    # Primetime markieren
    ax.axvspan(20, 23, alpha=0.08, color="red", label="Primetime")
    ax.legend(loc="upper left", fontsize=8)
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "09_tagesverlauf_zielgruppe.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Analyse: Junge vs. Alte – Primetime-Fokus
# ---------------------------------------------------------------------------

def primetime_zielgruppen(df: pd.DataFrame) -> pd.DataFrame:
    """Welche Zielgruppen dominieren die Primetime (20-22 Uhr)?"""
    pt = df[(df["stunde"] >= 20) & (df["stunde"] < 23)].copy()
    if pt.empty:
        return pd.DataFrame()

    result = (
        pt.groupby("zielgruppe")
        .size()
        .reset_index(name="primetime_sendungen")
        .sort_values("primetime_sendungen", ascending=False)
    )

    all_counts = (
        df.groupby("zielgruppe")
        .size()
        .reset_index(name="gesamt_sendungen")
    )
    result = pd.merge(result, all_counts, on="zielgruppe")
    result["primetime_quote_%"] = (
        result["primetime_sendungen"] / result["gesamt_sendungen"] * 100
    ).round(1)
    return result


def plot_primetime_zielgruppen(pt_df: pd.DataFrame):
    if pt_df.empty:
        return

    fig, ax = plt.subplots(figsize=(10, 5))
    colors = {
        "Kinder/Jugendliche (0-17)": "#66BB6A",
        "Junge Erwachsene (18-34)":  "#42A5F5",
        "Mittleres Alter (35-49)":   "#FFA726",
        "Best Ager (50-64)":         "#EF5350",
        "Senioren (65+)":            "#AB47BC",
        "Unbekannt":                 "#BDBDBD",
    }
    bar_colors = [colors.get(z, "#999") for z in pt_df["zielgruppe"]]
    bars = ax.bar(pt_df["zielgruppe"], pt_df["primetime_sendungen"],
                  color=bar_colors, edgecolor="white")
    ax.bar_label(bars, padding=3)
    ax.set_title("Primetime (20–23 Uhr): Welche Zielgruppe wird bedient?",
                 fontsize=13)
    ax.set_ylabel("Anzahl Sendungen")
    plt.xticks(rotation=25, ha="right")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "10_primetime_zielgruppen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Textanalyse: Sprachkomplexität als Proxy für Bildungsgrad
# ---------------------------------------------------------------------------

def analyse_sprachkomplexitaet(df: pd.DataFrame) -> pd.DataFrame:
    """
    Einfacher Proxy: Durchschnittliche Wortlänge und Satzlänge
    in Sendungsbeschreibungen als Indikator für Zielgruppen-Bildungsniveau.
    """
    def avg_word_length(text: str) -> float:
        words = re.findall(r'\b\w+\b', str(text))
        if not words:
            return 0
        return sum(len(w) for w in words) / len(words)

    def avg_sentence_length(text: str) -> float:
        sentences = re.split(r'[.!?]+', str(text))
        sentences = [s.strip() for s in sentences if len(s.strip()) > 5]
        if not sentences:
            return 0
        return sum(len(s.split()) for s in sentences) / len(sentences)

    df = df.copy()
    df["avg_wortlaenge"] = df["beschreibung"].apply(avg_word_length)
    df["avg_satzlaenge"] = df["beschreibung"].apply(avg_sentence_length)

    result = (
        df[df["zielgruppe"] != "Unbekannt"]
        .groupby("zielgruppe")[["avg_wortlaenge", "avg_satzlaenge"]]
        .mean()
        .round(2)
        .reset_index()
    )
    return result


def plot_sprachkomplexitaet(lang_df: pd.DataFrame):
    if lang_df.empty:
        return

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))

    for ax, col, label in [
        (axes[0], "avg_wortlaenge", "Durchschn. Wortlänge (Zeichen)"),
        (axes[1], "avg_satzlaenge", "Durchschn. Satzlänge (Wörter)"),
    ]:
        ax.barh(lang_df["zielgruppe"], lang_df[col], color="#1565C0", alpha=0.8)
        ax.set_xlabel(label)
        ax.set_title(f"{label}\nje Zielgruppe")
        for i, v in enumerate(lang_df[col]):
            ax.text(v + 0.05, i, f"{v:.2f}", va="center", fontsize=9)

    plt.suptitle("Sprachkomplexität der Sendungsbeschreibungen\n"
                 "(Proxy für Bildungsgrad der Zielgruppe)", fontsize=12)
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "11_sprachkomplexitaet.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Bericht exportieren
# ---------------------------------------------------------------------------

def export_bericht(zg_df: pd.DataFrame, diff_df: pd.DataFrame,
                   pt_df: pd.DataFrame):
    path = os.path.join(OUTPUT_DIR, "zielgruppen_bericht.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("=== ÖRR Zielgruppen-Analyse ===\n\n")
        f.write("--- Sendezeit nach Zielgruppe ---\n")
        f.write(zg_df.to_string(index=False))
        f.write("\n\n")

        if not diff_df.empty:
            f.write("--- Über-/Unterrepräsentation ---\n")
            f.write(diff_df[["zielgruppe", "anteil_%", "bev_%",
                              "differenz_%"]].to_string(index=False))
            overrep = diff_df[diff_df["differenz_%"] > 5]
            underrep = diff_df[diff_df["differenz_%"] < -5]
            if not overrep.empty:
                f.write(f"\n\nSTARK ÜBERREPRÄSENTIERT (+5pp): "
                        f"{', '.join(overrep['zielgruppe'])}\n")
            if not underrep.empty:
                f.write(f"STARK UNTERREPRÄSENTIERT (-5pp): "
                        f"{', '.join(underrep['zielgruppe'])}\n")
        f.write("\n\n")

        if not pt_df.empty:
            f.write("--- Primetime-Analyse ---\n")
            f.write(pt_df.to_string(index=False))
            f.write("\n")

    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("ÖRR Zielgruppen-Analyse")
    print("=" * 60)

    print("\n[1/6] Lade Programmdaten...")
    df = load_data(DAYS_BACK)
    if df.empty:
        print("[FEHLER] Keine Daten verfügbar.")
        return

    print("\n[2/6] Klassifiziere Zielgruppen...")
    zg_df, df = analyse_zielgruppen(df)
    print(zg_df.to_string(index=False))

    print("\n[3/6] Vergleiche mit Bevölkerungsstruktur...")
    diff_df = plot_programm_vs_bevoelkerung(zg_df)
    print(diff_df[["zielgruppe", "anteil_%", "bev_%",
                   "differenz_%"]].to_string(index=False))

    print("\n[4/6] Erstelle Heatmap und Tagesverlauf...")
    stunden_heatmap(df)
    plot_tagesverlauf(df)

    print("\n[5/6] Analysiere Primetime...")
    pt_df = primetime_zielgruppen(df)
    if not pt_df.empty:
        print(pt_df.to_string(index=False))
        plot_primetime_zielgruppen(pt_df)

    print("\n[6/6] Sprachkomplexität...")
    lang_df = analyse_sprachkomplexitaet(df)
    if not lang_df.empty:
        print(lang_df.to_string(index=False))
        plot_sprachkomplexitaet(lang_df)

    export_bericht(zg_df, diff_df, pt_df)

    # Annotierte Daten speichern
    df.to_csv(os.path.join(OUTPUT_DIR, "programm_mit_zielgruppe.csv"),
              index=False, encoding="utf-8-sig")

    print("\n" + "=" * 60)
    print(f"Fertig. Grafiken in: {os.path.abspath(OUTPUT_DIR)}/")
    print("=" * 60)


if __name__ == "__main__":
    main()
