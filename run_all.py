"""
ÖRR Analyse – Komplettdurchlauf
Führt alle Analyse-Module sequenziell aus.
"""

import subprocess
import sys
import os

scripts = [
    ("Politische Ausgewogenheit",  "analyze.py"),
    ("Talk-Show Gäste",            "talkshow_gaeste.py"),
    ("Zielgruppen-Analyse",        "zielgruppen_analyse.py"),
    ("Dauerschleifen-Erkennung",   "dauerschleifen.py"),
]

def main():
    base = os.path.dirname(os.path.abspath(__file__))
    print("=" * 60)
    print("ÖRR VOLLANALYSE")
    print("=" * 60)
    for name, script in scripts:
        print(f"\n>>> {name} ({script})")
        print("-" * 40)
        result = subprocess.run(
            [sys.executable, os.path.join(base, script)],
            cwd=base,
        )
        if result.returncode != 0:
            print(f"[WARN] {script} mit Fehlercode {result.returncode} beendet.")

    print("\n" + "=" * 60)
    print(f"Alle Analysen abgeschlossen.")
    print(f"Ergebnisse: {os.path.join(base, 'output')}/")
    print("=" * 60)

if __name__ == "__main__":
    main()
