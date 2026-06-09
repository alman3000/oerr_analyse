"""
Talk-Show Gäste-Analyse (manuell / Wikipedia-basiert)
======================================================
Scrapt Gästelisten von Wikipedia-Seiten der großen ARD/ZDF-Talkshows
und wertet Parteizugehörigkeit aus.

pip install requests beautifulsoup4 pandas matplotlib
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
import matplotlib.pyplot as plt
import re
import time
import os

OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Wikipedia-Seiten mit Gästelisten (Episodenlisten)
# Diese Seiten enthalten tabellarisch Gäste und Datum
WIKIPEDIA_QUELLEN = {
    "Hart aber fair": "https://de.wikipedia.org/wiki/Hart_aber_fair/Episodenliste",
    "Maybrit Illner":  "https://de.wikipedia.org/wiki/Maybrit_Illner/Episodenliste",
    "Markus Lanz":     "https://de.wikipedia.org/wiki/Markus_Lanz_(Talkshow)/Episodenliste",
    "Maischberger":    "https://de.wikipedia.org/wiki/Maischberger/Episodenliste",
}

# Partei-Zuordnung: Nachname -> Partei
# Erweitere diese Liste für präzisere Ergebnisse
PERSON_PARTEI = {
    # CDU/CSU
    "Merz": "CDU/CSU", "Laschet": "CDU/CSU", "Söder": "CDU/CSU",
    "Spahn": "CDU/CSU", "Klöckner": "CDU/CSU", "Röttgen": "CDU/CSU",
    "Braun": "CDU/CSU", "Wanderwitz": "CDU/CSU", "Linnemann": "CDU/CSU",
    "Dobrindt": "CDU/CSU", "Friedrich": "CDU/CSU", "Seehofer": "CDU/CSU",
    # SPD
    "Scholz": "SPD", "Klingbeil": "SPD", "Esken": "SPD",
    "Kühnert": "SPD", "Lauterbach": "SPD", "Heil": "SPD",
    "Pistorius": "SPD", "Mützenich": "SPD", "Giffey": "SPD",
    "Stegner": "SPD", "Faeser": "SPD",
    # Grüne
    "Habeck": "Grüne", "Baerbock": "Grüne", "Lang": "Grüne",
    "Nouripour": "Grüne", "Özdemir": "Grüne", "Göring-Eckardt": "Grüne",
    "Hofreiter": "Grüne", "Roth": "Grüne", "Lemke": "Grüne",
    "Graichen": "Grüne",
    # FDP
    "Lindner": "FDP", "Wissing": "FDP", "Buschmann": "FDP",
    "Strack-Zimmermann": "FDP", "Kubicki": "FDP", "Stark-Watzinger": "FDP",
    "Dürr": "FDP",
    # AfD
    "Weidel": "AfD", "Chrupalla": "AfD", "Gauland": "AfD",
    "Storch": "AfD", "Höcke": "AfD", "Meuthen": "AfD",
    "Pazderski": "AfD", "Bystron": "AfD",
    # Linke
    "Wagenknecht": "BSW/Linke", "Wissler": "Linke", "Schirdewan": "Linke",
    "Bartsch": "Linke", "Riexinger": "Linke", "Gysi": "Linke",
}

PARTEI_FARBEN = {
    "CDU/CSU":    "#333333",
    "SPD":        "#E3000F",
    "Grüne":      "#46962b",
    "FDP":        "#FFED00",
    "AfD":        "#009EE0",
    "Linke":      "#BE3075",
    "BSW/Linke":  "#8B0000",
    "unbekannt":  "#AAAAAA",
}


def scrape_wikipedia_episodenliste(show_name: str, url: str) -> list[dict]:
    """Scrapt Gästeliste von Wikipedia-Episodenseite."""
    print(f"  Scraping: {show_name} ...")
    try:
        r = requests.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (Forschungsprojekt Medienanalyse)"
        })
        r.raise_for_status()
    except Exception as e:
        print(f"    [FEHLER] {e}")
        return []

    soup = BeautifulSoup(r.content, "html.parser")
    records = []

    for table in soup.find_all("table", class_="wikitable"):
        headers = [th.get_text(strip=True).lower()
                   for th in table.find_all("th")]

        # Spaltenindex für Datum und Gäste ermitteln
        datum_idx = next(
            (i for i, h in enumerate(headers) if "datum" in h or "sendedatum" in h),
            None
        )
        gaeste_idx = next(
            (i for i, h in enumerate(headers)
             if "gast" in h or "gesprächspartner" in h or "teilnehmer" in h),
            None
        )

        if datum_idx is None or gaeste_idx is None:
            continue

        for row in table.find_all("tr")[1:]:
            cells = row.find_all(["td", "th"])
            if len(cells) <= max(datum_idx, gaeste_idx):
                continue

            datum_text = cells[datum_idx].get_text(strip=True)
            gaeste_text = cells[gaeste_idx].get_text(separator=", ", strip=True)

            # Gäste-Namen extrahieren und Partei zuordnen
            for name, partei in PERSON_PARTEI.items():
                if name.lower() in gaeste_text.lower():
                    records.append({
                        "show":   show_name,
                        "datum":  datum_text,
                        "person": name,
                        "partei": partei,
                        "gaeste_raw": gaeste_text[:200],
                    })

    print(f"    -> {len(records)} Gäste-Einträge gefunden.")
    return records


def analyze_and_plot(df: pd.DataFrame):
    if df.empty:
        print("[WARN] Keine Daten für Analyse.")
        return

    # Gesamtübersicht nach Partei
    partei_counts = df.groupby("partei").size().reset_index(name="Auftritte")
    partei_counts = partei_counts.sort_values("Auftritte", ascending=False)

    print("\n=== Gäste-Auftritte nach Partei ===")
    print(partei_counts.to_string(index=False))

    # Plot 1: Gesamt
    fig, ax = plt.subplots(figsize=(10, 5))
    colors = [PARTEI_FARBEN.get(p, "#999") for p in partei_counts["partei"]]
    bars = ax.bar(partei_counts["partei"], partei_counts["Auftritte"],
                  color=colors, edgecolor="white")
    ax.bar_label(bars, padding=3)
    ax.set_title("Gäste-Auftritte in ARD/ZDF-Talkshows nach Parteizugehörigkeit",
                 fontsize=13)
    ax.set_ylabel("Anzahl Auftritte")
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "05_talkshow_gaeste_gesamt.png")
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"\n  -> {path}")

    # Plot 2: Pro Show aufgeschlüsselt
    if "show" in df.columns:
        pivot = (
            df.groupby(["show", "partei"])
            .size()
            .reset_index(name="Auftritte")
            .pivot(index="show", columns="partei", values="Auftritte")
            .fillna(0)
        )
        pivot.plot(kind="bar", figsize=(12, 6),
                   color=[PARTEI_FARBEN.get(c, "#999") for c in pivot.columns])
        plt.title("Gäste-Auftritte je Talkshow und Partei", fontsize=13)
        plt.ylabel("Auftritte")
        plt.xticks(rotation=30, ha="right")
        plt.legend(title="Partei", bbox_to_anchor=(1.01, 1), loc="upper left")
        plt.tight_layout()
        path = os.path.join(OUTPUT_DIR, "06_talkshow_gaeste_pro_show.png")
        plt.savefig(path, dpi=150)
        plt.close()
        print(f"  -> {path}")

    # Ungleichgewicht berechnen
    if len(partei_counts) >= 2:
        top = partei_counts.iloc[0]
        bottom = partei_counts.iloc[-1]
        ratio = top["Auftritte"] / max(bottom["Auftritte"], 1)
        print(f"\nUngleichgewicht: {top['partei']} ({top['Auftritte']}x) "
              f"vs. {bottom['partei']} ({bottom['Auftritte']}x) "
              f"= Faktor {ratio:.1f}")

    # CSV speichern
    csv_path = os.path.join(OUTPUT_DIR, "talkshow_gaeste.csv")
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"  -> {csv_path}")


def main():
    print("=" * 60)
    print("Talk-Show Gäste-Analyse (Wikipedia)")
    print("=" * 60)

    all_records = []
    for show_name, url in WIKIPEDIA_QUELLEN.items():
        records = scrape_wikipedia_episodenliste(show_name, url)
        all_records.extend(records)
        time.sleep(1)  # Wikipedia-freundlich

    df = pd.DataFrame(all_records)

    if df.empty:
        print("\n[INFO] Keine Daten von Wikipedia geladen.")
        print("       Mögliche Ursachen:")
        print("       - Wikipedia hat die Seitenstruktur geändert")
        print("       - Netzwerkproblem")
        print("       Tipp: Prüfe die URLs manuell und passe den Scraper an.")
        return

    analyze_and_plot(df)
    print("\nFertig.")


if __name__ == "__main__":
    main()
