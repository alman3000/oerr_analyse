"""
Öffentlich-Rechtliche Rundfunk Programm-Analyse
================================================
Analysiert ARD und ZDF auf programmatische Ausgewogenheit.

Methoden:
  1. EPG-Daten holen (via daten_laden.py: Fernsehsuche-API, XMLTV, Tagesschau-API)
  2. Talk-Show-Gäste nach Parteizugehörigkeit auswerten
  3. Themenverteilung in Sendungsbeschreibungen per Keyword-Matching
  4. Visualisierung

Installation:
  pip install requests pandas matplotlib seaborn beautifulsoup4 lxml
"""

import re
import os
from collections import defaultdict

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import seaborn as sns

from daten_laden import lade_alle_daten

OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)
DAYS_BACK = 30
CACHE = os.path.join(OUTPUT_DIR, "rohdaten.csv")

# Politische Zuordnung für Gäste-Keyword-Matching
# Ergänze hier bekannte Personen / Parteivertreter
PARTY_KEYWORDS: dict[str, list[str]] = {
    "CDU/CSU": [
        "Friedrich Merz", "Armin Laschet", "Markus Söder", "Jens Spahn",
        "Annegret Kramp-Karrenbauer", "Julia Klöckner", "Paul Ziemiak",
        "Helge Braun", "Norbert Röttgen", "Friedrich Merz",
    ],
    "SPD": [
        "Olaf Scholz", "Lars Klingbeil", "Saskia Esken", "Kevin Kühnert",
        "Karl Lauterbach", "Hubertus Heil", "Boris Pistorius",
        "Rolf Mützenich", "Franziska Giffey",
    ],
    "Grüne": [
        "Robert Habeck", "Annalena Baerbock", "Ricarda Lang", "Omid Nouripour",
        "Cem Özdemir", "Katrin Göring-Eckardt", "Anton Hofreiter",
        "Claudia Roth", "Steffi Lemke",
    ],
    "FDP": [
        "Christian Lindner", "Volker Wissing", "Marco Buschmann",
        "Marie-Agnes Strack-Zimmermann", "Johannes Vogel", "Wolfgang Kubicki",
        "Bettina Stark-Watzinger",
    ],
    "AfD": [
        "Alice Weidel", "Tino Chrupalla", "Alexander Gauland",
        "Beatrix von Storch", "Petr Bystron", "Björn Höcke",
        "Jörg Meuthen", "Georg Pazderski",
    ],
    "Linke": [
        "Sahra Wagenknecht", "Janine Wissler", "Martin Schirdewan",
        "Dietmar Bartsch", "Bernd Riexinger", "Gregor Gysi",
    ],
    "BSW": [
        "Sahra Wagenknecht", "Amira Mohamed Ali", "Klaus Ernst",
    ],
}

# Themen-Keyword-Gruppen für die Themenanalyse
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "Klima/Umwelt": [
        "klima", "klimawandel", "co2", "emission", "erneuerbar", "solar",
        "windkraft", "nachhaltigkeit", "umwelt", "naturschutz",
    ],
    "Migration/Asyl": [
        "migration", "migrant", "flüchtling", "asyl", "einwanderung",
        "abschiebung", "grenzschutz", "integration",
    ],
    "Wirtschaft": [
        "wirtschaft", "inflation", "rezession", "bürgergeld", "rente",
        "haushalt", "schulden", "steuern", "mindestlohn", "arbeitslosigkeit",
    ],
    "Ukraine/Russland": [
        "ukraine", "russland", "putin", "krieg", "nato", "waffen",
        "sanktion", "geflüchtete",
    ],
    "Gesundheit": [
        "gesundheit", "krankenhaus", "pflege", "impf", "corona", "medizin",
        "krankenkasse",
    ],
    "Soziales": [
        "sozial", "armut", "obdachlos", "kinderg", "familie", "bildung",
        "schule",
    ],
    "Sicherheit/Kriminalität": [
        "kriminalität", "polizei", "terror", "sicherheit", "messer",
        "gewalt", "straftat",
    ],
    "Internationale Politik": [
        "außenpolitik", "diplomatie", "eu", "europa", "usa", "china",
        "nahost", "israel", "gaza",
    ],
}

# Bekannte politische Talkshows auf ARD/ZDF
TALK_SHOWS = [
    "Hart aber fair",
    "Anne Will",
    "Maybrit Illner",
    "Markus Lanz",
    "Caren Miosga",
    "Phönix Runde",
    "Presseclub",
    "Berliner Runde",
    "Farbe bekennen",
    "Menschen bei Maischberger",
    "Maischberger",
]

# ---------------------------------------------------------------------------
# 4. Analyse: Gäste nach Parteizugehörigkeit
# ---------------------------------------------------------------------------

def count_party_mentions(df: pd.DataFrame) -> pd.DataFrame:
    """Zählt Nennungen von Parteipolitikern in Titeln/Beschreibungen."""
    counts: dict[str, int] = defaultdict(int)
    text_cols = ["titel", "untertitel", "beschreibung"]

    for _, row in df.iterrows():
        combined = " ".join(str(row.get(c, "")) for c in text_cols)
        for party, names in PARTY_KEYWORDS.items():
            for name in names:
                if name.lower() in combined.lower():
                    counts[party] += 1
                    break  # pro Sendung nur einmal pro Partei zählen

    result = pd.DataFrame(
        list(counts.items()), columns=["Partei", "Nennungen"]
    ).sort_values("Nennungen", ascending=False)
    return result


# ---------------------------------------------------------------------------
# 5. Analyse: Themenverteilung
# ---------------------------------------------------------------------------

def classify_topics(df: pd.DataFrame) -> pd.DataFrame:
    """Klassifiziert Sendungen nach Themen per Keyword-Matching."""
    topic_counts: dict[str, int] = defaultdict(int)
    text_cols = ["titel", "untertitel", "beschreibung"]

    for _, row in df.iterrows():
        combined = " ".join(str(row.get(c, "")) for c in text_cols).lower()
        matched = False
        for topic, keywords in TOPIC_KEYWORDS.items():
            if any(kw in combined for kw in keywords):
                topic_counts[topic] += 1
                matched = True
        if not matched:
            topic_counts["Sonstiges"] += 1

    result = pd.DataFrame(
        list(topic_counts.items()), columns=["Thema", "Sendungen"]
    ).sort_values("Sendungen", ascending=False)
    return result


# ---------------------------------------------------------------------------
# 6. Analyse: Talk-Show-Filterung
# ---------------------------------------------------------------------------

def filter_talkshows(df: pd.DataFrame) -> pd.DataFrame:
    mask = df["titel"].apply(
        lambda t: any(show.lower() in str(t).lower() for show in TALK_SHOWS)
    )
    return df[mask].copy()


# ---------------------------------------------------------------------------
# 7. Analyse: Primetime vs. Randzeiten
# ---------------------------------------------------------------------------

def primetime_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Vergleicht Themenverteilung in Primetime (20-23 Uhr) vs. Rest."""
    def is_primetime(start_str: str) -> bool:
        try:
            hour = int(str(start_str).split("T")[-1][:2].split(":")[-1]
                       if "T" not in str(start_str)
                       else str(start_str).split("T")[1][:2])
            return 20 <= hour < 23
        except Exception:
            return False

    df = df.copy()
    df["primetime"] = df["start"].apply(is_primetime)

    text_cols = ["titel", "untertitel", "beschreibung"]
    records = []
    for _, row in df.iterrows():
        combined = " ".join(str(row.get(c, "")) for c in text_cols).lower()
        for topic, keywords in TOPIC_KEYWORDS.items():
            if any(kw in combined for kw in keywords):
                records.append({
                    "Thema": topic,
                    "Zeitslot": "Primetime" if row["primetime"] else "Randzeit",
                })

    if not records:
        return pd.DataFrame()

    result = (
        pd.DataFrame(records)
        .groupby(["Thema", "Zeitslot"])
        .size()
        .reset_index(name="Anzahl")
    )
    return result


# ---------------------------------------------------------------------------
# 8. Visualisierungen
# ---------------------------------------------------------------------------

def plot_party_balance(party_df: pd.DataFrame):
    if party_df.empty:
        print("[WARN] Keine Parteimensugnsdaten zum Plotten.")
        return

    fig, ax = plt.subplots(figsize=(10, 5))
    colors = {
        "CDU/CSU": "#000000", "SPD": "#E3000F", "Grüne": "#46962b",
        "FDP": "#FFED00", "AfD": "#009EE0", "Linke": "#BE3075",
        "BSW": "#6B0F1A",
    }
    bar_colors = [colors.get(p, "#999999") for p in party_df["Partei"]]
    bars = ax.bar(party_df["Partei"], party_df["Nennungen"],
                  color=bar_colors, edgecolor="white")
    ax.bar_label(bars, padding=3)
    ax.set_title("Nennung von Parteipolitikern in ARD/ZDF-Sendungen\n"
                 f"(letzten {DAYS_BACK} Tage)", fontsize=13)
    ax.set_ylabel("Sendungen mit Erwähnung")
    ax.set_xlabel("Partei")
    ax.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "01_partei_nennungen.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


def plot_topic_distribution(topic_df: pd.DataFrame):
    if topic_df.empty:
        print("[WARN] Keine Themendaten zum Plotten.")
        return

    fig, ax = plt.subplots(figsize=(10, 6))
    sns.barplot(data=topic_df, y="Thema", x="Sendungen",
                palette="Blues_r", ax=ax)
    ax.set_title(f"Themenverteilung in ARD/ZDF\n(letzten {DAYS_BACK} Tage)",
                 fontsize=13)
    ax.set_xlabel("Anzahl Sendungen")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "02_themenverteilung.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


def plot_primetime_vs_randzeit(primetime_df: pd.DataFrame):
    if primetime_df.empty:
        print("[WARN] Keine Primetime-Daten zum Plotten.")
        return

    pivot = primetime_df.pivot(
        index="Thema", columns="Zeitslot", values="Anzahl"
    ).fillna(0)
    pivot.plot(kind="barh", figsize=(10, 6),
               color=["#2196F3", "#FF9800"])
    plt.title("Themen: Primetime (20-23h) vs. Randzeiten", fontsize=13)
    plt.xlabel("Anzahl Sendungen")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "03_primetime_vs_randzeit.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


def plot_sender_comparison(party_df_ard: pd.DataFrame,
                           party_df_zdf: pd.DataFrame):
    """Vergleicht Partei-Nennungen zwischen ARD und ZDF."""
    if party_df_ard.empty or party_df_zdf.empty:
        return

    merged = pd.merge(
        party_df_ard.rename(columns={"Nennungen": "ARD"}),
        party_df_zdf.rename(columns={"Nennungen": "ZDF"}),
        on="Partei", how="outer"
    ).fillna(0)

    merged.set_index("Partei")[["ARD", "ZDF"]].plot(
        kind="bar", figsize=(10, 5), color=["#1565C0", "#C62828"]
    )
    plt.title("Parteipolitiker-Nennungen: ARD vs. ZDF", fontsize=13)
    plt.ylabel("Sendungen")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "04_ard_vs_zdf.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"  -> {path}")


# ---------------------------------------------------------------------------
# 9. Statistische Kennzahlen exportieren
# ---------------------------------------------------------------------------

def export_statistics(df: pd.DataFrame, party_df: pd.DataFrame,
                      topic_df: pd.DataFrame):
    path = os.path.join(OUTPUT_DIR, "statistiken.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("=== ÖRR Programm-Analyse ===\n\n")
        f.write(f"Analysezeitraum: letzte {DAYS_BACK} Tage\n")
        f.write(f"Gesamt-Sendungen: {len(df)}\n")
        f.write(f"Davon Talkshows: {len(filter_talkshows(df))}\n\n")

        f.write("--- Parteipolitiker-Nennungen ---\n")
        f.write(party_df.to_string(index=False))
        f.write("\n\n")

        if len(party_df) >= 2:
            top = party_df.iloc[0]
            bottom = party_df.iloc[-1]
            ratio = top["Nennungen"] / max(bottom["Nennungen"], 1)
            f.write(
                f"Ungleichgewichts-Faktor: {top['Partei']} wird "
                f"{ratio:.1f}x häufiger genannt als {bottom['Partei']}\n\n"
            )

        f.write("--- Themenverteilung ---\n")
        f.write(topic_df.to_string(index=False))
        f.write("\n")

    print(f"  -> {path}")
    return path


# ---------------------------------------------------------------------------
# 10. Hauptprogramm
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("ÖRR Programm-Analyse")
    print("=" * 60)

    print(f"\n[1/5] Lade Programmdaten (letzte {DAYS_BACK} Tage)...")
    df = lade_alle_daten(tage=DAYS_BACK, cache_pfad=CACHE)
    if df.empty:
        print("[ABBRUCH] Keine Daten verfügbar.")
        return
    print(f"  Gesamt: {len(df)} Sendungen")

    # Analysen
    print("\n[3/5] Analysiere Parteipolitiker-Nennungen...")
    party_df = count_party_mentions(df)
    print(party_df.to_string(index=False))

    ard_sender = ["Das Erste", "WDR", "MDR", "NDR", "SWR", "BR",
                  "ONE", "tagesschau24", "Phoenix"]
    ard_df = df[df["sender"].isin(ard_sender)]
    zdf_df = df[df["sender"].isin(["ZDF", "ZDF Neo", "ZDF-Info", "3sat"])]
    party_df_ard = count_party_mentions(ard_df)
    party_df_zdf = count_party_mentions(zdf_df)

    print("\n[4/5] Analysiere Themenverteilung...")
    topic_df = classify_topics(df)
    print(topic_df.to_string(index=False))

    primetime_df = primetime_analysis(df)

    # Visualisierungen
    print("\n[5/5] Erstelle Grafiken...")
    plot_party_balance(party_df)
    plot_topic_distribution(topic_df)
    plot_primetime_vs_randzeit(primetime_df)
    plot_sender_comparison(party_df_ard, party_df_zdf)

    stats_path = export_statistics(df, party_df, topic_df)

    print("\n" + "=" * 60)
    print(f"Fertig. Ausgabe in: {os.path.abspath(OUTPUT_DIR)}/")
    print("=" * 60)


if __name__ == "__main__":
    main()
