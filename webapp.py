"""
ÖRR Programm-Analyse — Streamlit Webapp
========================================
Start:  streamlit run webapp.py
"""

import os
import re
import sys
from collections import defaultdict
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from db import (lade_sendungen, lade_sendungen_kompakt, lade_datum_titel_agg,
                lade_episoden_detail, lade_doku_jahre,
                lade_agg, lade_wdh_agg, lade_wdh_heatmap, lade_tagesschau, db_statistik)
from daten_laden import NACHRICHTEN_FORMATE, RELEVANTE_SENDER

# ---------------------------------------------------------------------------
# Seiten-Konfiguration
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="ÖRR Programm-Analyse",
    page_icon="📺",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Konstanten
# ---------------------------------------------------------------------------

PARTEI_FARBEN = {
    "CDU/CSU": "#333333", "SPD": "#E3000F", "Grüne": "#46962b",
    "FDP":     "#FFD700", "AfD": "#009EE0", "Linke": "#BE3075",
    "BSW":     "#8B0000",
}

PARTY_KEYWORDS: dict[str, list[str]] = {
    "CDU/CSU": ["Friedrich Merz", "Armin Laschet", "Markus Söder", "Jens Spahn",
                "Norbert Röttgen", "Helge Braun", "Dobrindt", "Linnemann"],
    "SPD":     ["Olaf Scholz", "Lars Klingbeil", "Saskia Esken", "Kevin Kühnert",
                "Karl Lauterbach", "Boris Pistorius", "Hubertus Heil"],
    "Grüne":   ["Robert Habeck", "Annalena Baerbock", "Ricarda Lang", "Omid Nouripour",
                "Cem Özdemir", "Göring-Eckardt", "Anton Hofreiter"],
    "FDP":     ["Christian Lindner", "Volker Wissing", "Marco Buschmann",
                "Strack-Zimmermann", "Wolfgang Kubicki"],
    "AfD":     ["Alice Weidel", "Tino Chrupalla", "Alexander Gauland",
                "Beatrix von Storch", "Björn Höcke"],
    "Linke":   ["Janine Wissler", "Martin Schirdewan", "Dietmar Bartsch", "Gregor Gysi"],
    "BSW":     ["Sahra Wagenknecht", "Amira Mohamed Ali"],
}

TOPIC_KEYWORDS: dict[str, list[str]] = {
    "Klima/Umwelt":           ["klima", "co2", "erneuerbar", "solar", "nachhaltigkeit", "umwelt"],
    "Migration/Asyl":         ["migration", "flüchtling", "asyl", "einwanderung", "abschiebung"],
    "Wirtschaft":             ["wirtschaft", "inflation", "rezession", "haushalt", "schulden", "mindestlohn"],
    "Ukraine/Russland":       ["ukraine", "russland", "putin", "krieg", "nato"],
    "Gesundheit":             ["gesundheit", "krankenhaus", "pflege", "impf", "arzt"],
    "Soziales":               ["sozial", "armut", "familie", "bildung", "schule", "kinder"],
    "Sicherheit/Kriminalität":["kriminalität", "polizei", "terror", "sicherheit", "gewalt"],
    "Internationale Politik": ["außenpolitik", "eu", "europa", "usa", "china", "nahost"],
}

BEVOELKERUNG = {
    "Kinder/Jugendliche (0–17)": 18.0,
    "Junge Erwachsene (18–34)":  19.0,
    "Mittleres Alter (35–49)":   19.5,
    "Best Ager (50–64)":         21.5,
    "Senioren (65+)":            22.0,
}

GENRE_ZIELGRUPPE = {
    "Kindersendung": "Kinder/Jugendliche (0–17)",
    "Kinderfilm":    "Kinder/Jugendliche (0–17)",
    "Zeichentrick":  "Kinder/Jugendliche (0–17)",
    "Animation":     "Kinder/Jugendliche (0–17)",
    "Comedy":        "Junge Erwachsene (18–34)",
    "Late Night":    "Junge Erwachsene (18–34)",
    "Doku":          "Mittleres Alter (35–49)",
    "Dokumentation": "Mittleres Alter (35–49)",
    "Reportage":     "Mittleres Alter (35–49)",
    "Nachrichten":   "Mittleres Alter (35–49)",
    "Magazin":       "Mittleres Alter (35–49)",
    "Krimi":         "Best Ager (50–64)",
    "Heimatfilm":    "Best Ager (50–64)",
    "Fernsehfilm":   "Best Ager (50–64)",
    "Spielfilm":     "Best Ager (50–64)",
    "Drama":         "Best Ager (50–64)",
    "Soap":          "Best Ager (50–64)",
    "Unterhaltung":  "Best Ager (50–64)",
    "Volksmusik":    "Senioren (65+)",
    "Schlager":      "Senioren (65+)",
    "Gottesdienst":  "Senioren (65+)",
    "Ratgeber":      "Senioren (65+)",
    "Talkshow":      "Senioren (65+)",
}

ZIELGRUPPE_KEYWORDS = {
    "Kinder/Jugendliche (0–17)": ["sendung mit der maus", "logo!", "kinder", "kika", "cartoon"],
    "Junge Erwachsene (18–34)":  ["heute-show", "böhmermann", "satire", "neo", "comedy"],
    "Mittleres Alter (35–49)":   ["panorama", "monitor", "wiso", "plusminus", "doku"],
    "Best Ager (50–64)":         ["tatort", "polizeiruf", "krimi", "rote rosen", "sturm der liebe"],
    "Senioren (65+)":            ["volksmusik", "schlager", "gottesdienst", "rentnercops", "derrick"],
}

# Nachrichten-Sendungen aus Dauerschleifen-Analyse ausschließen –
# sie laufen erwartungsgemäß täglich.
# (wird aus daten_laden importiert, hier als Fallback)
_NACHRICHTEN_FALLBACK = {
    "tagesschau", "heute", "Tagesthemen", "heute-journal",
    "MDR aktuell", "NDR aktuell", "Sportschau", "Brennpunkt",
}

ZOMBIE_SENDUNGEN = {
    # Unterhaltungsformate – diese SOLLTEN NICHT ewig laufen
    "Tatort":             1970,
    "Polizeiruf 110":     1971,
    "Der Alte":           1977,
    "Aktenzeichen XY":    1967,
    "Ein Fall für zwei":  1981,
    "SOKO München":       1978,
    "SOKO Leipzig":       2001,
    "SOKO Stuttgart":     2009,
    "Rosenheim-Cops":     2002,
    "Sturm der Liebe":    2005,
    "Rote Rosen":         2006,
    "Dahoam is Dahoam":   2007,
    "Sendung mit der Maus": 1971,  # legitim, aber 50+ Jahre
}

# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------
# Formatklassifizierung
# ---------------------------------------------------------------------------
# Priorität: 1. Genre-Tag (XMLTV)  2. Titelpattern  3. Sonstiges
# Kategorien: Nachrichten · Magazin/Regional · Talkshow · Quiz/Show ·
#             Serie/Krimi · Soap · Dokumentation · Sport · Kinder · Sonstiges

_FORMAT_GENRE = {
    "nachrichten":   "Nachrichten",
    "magazin":       "Magazin/Regional",
    "talkshow":      "Talkshow",
    "show":          "Quiz/Show",
    "comedy":        "Quiz/Show",
    "sitcom":        "Serie",
    "krimi":         "Serie/Krimi",
    "drama":         "Serie",
    "soap":          "Soap",
    "dokumentation": "Dokumentation",
    "dokumentarfilm":"Dokumentation",
    "doku":          "Dokumentation",
    "wissen":        "Dokumentation",
    "geschichte":    "Dokumentation",
    "natur und tiere":"Dokumentation",
    "sport":         "Sport",
    "fußball":       "Sport",
    "ratgeber":      "Magazin/Regional",
    "unterhaltung":  "Quiz/Show",
    "musik":         "Unterhaltung",
    "kultur":        "Unterhaltung",
    "satire":        "Quiz/Show",
}

_FORMAT_TITEL = [
    # (Kategorie, [Schlüsselwörter im Titel — nur eindeutige Muster])
    ("Nachrichten", [
        "tagesschau", "tagesthemen", "nachtmagazin", "heute-journal",
        "heute journal", " aktuell", "nachrichten", "brennpunkt",
        "phoenix vor ort", "phoenix aktuell", "zib ", "br24", "ndr info",
        "sr info", "hessenschau", "sachsenspiegel", "mdr sachsen",
        "mdr thüringen", "mdr sachsen-anhalt", "rbb24", "buten un binnen",
        "landesschau", "abendschau", "lokalzeit", "aktuelle", "aktueller bericht",
    ]),
    ("Magazin/Regional", [
        "magazin", "monitor", "panorama", "kontraste", "report ",
        "plusminus", "wiso", "markt", "ratgeber", "brisant",
        "nordmagazin", "hamburg journal", "maintower", "hallo hessen",
        "hallo niedersachsen", "schleswig-holstein magazin", "nordkorea",
        "kölner treff", "wir in bayern", "mdr um", "das! rote sofa",
        "servicezeit", "landesschau", "expedition in die heimat",
        "kulturzeit", "stadtlandkunst", "stadt land kunst",
    ]),
    ("Talkshow", [
        "anne will", "maischberger", "hart aber fair", "markus lanz",
        "illner", "lanz", "plasberg", "will", "talk", "talkshow",
        "ndr talk", "kölner treff", "3nach9", "dreiviertelnacht",
    ]),
    ("Quiz/Show", [
        "gefragt", "gejagt", "wer weiß", "quizduell", "quizchampions",
        "super illu", "quiz", "wetten dass", "masked singer",
        "the voice", "game", "adventskalender", "extra 3",
        "heute-show", "böhmermann", "carolin kebekus", "satire",
        "krimi.de", "komödienstadel",
    ]),
    ("Soap", [
        "rote rosen", "sturm der liebe", "verbotene liebe",
        "lindenstraße", "marienhof", "unter uns", "gute zeiten",
        "alles was zählt",
    ]),
    ("Serie/Krimi", [
        "tatort", "polizeiruf", "rosenheim-cops", "rosenheim cops",
        "der alte", "soko ", "ein fall für zwei", "aktenzeichen xy",
        "kripo", "mordkommission", "ermittler", "cop", "wapo ",
        "marie brand", "maria wern", "morden im norden",
        "praxis mit meerblick", "die heiland", "heldt",
        "großstadtrevier", "notruf hafenkante", "alarm für cobra",
        "hubert ohne staller", "hubert und staller",
        "feuerwache", "feuer & flamme", "feuer und flamme",
    ]),
    ("Dokumentation", [
        "terra x", "universum", "37 grad", "leschs kosmos",
        "planet e", "zdf history", "zdf-history", "alpha-centauri",
        "nano ", "quarks", "42 - die antwort", "mareiv", "maretv",
        "elefant tiger", "eisenbahn-romantik", "eisenbahn romantik",
        "space night", "hüter der natur", "thunfisch", "faszination",
        "in unbekannten tiefen", "naturparadies", "dokumentation",
        "reportage", "die story",
    ]),
    ("Sport", [
        "sportschau", "sport im ersten", "ran ", "bundesliga",
        "champions league", "ard sport", "zdf sport",
        "ski ", "schwimm", "leichtathletik", "olympia",
    ]),
    ("Kinder", [
        "sendung mit der maus", "logo!", "kikaninchen", "schlümpfe",
        "löwenzahn", "unser sandmännchen", "sandmännchen",
        "dragon ball", "zeichentrick", "kika", "ard für kinder",
    ]),
    ("Unterhaltung", [
        "bob ross", "tele-gym", "aktiv und gesund", "kaffee oder tee",
        "wir in bayern", "dahoam is dahoam", "bergdoktor",
        "schwarzwaldklinik", "landarzt", "forsthaus falkenau",
        "inga lindström", "herzkino",
    ]),
]

def klassifiziere_format(titel: str, genre: str = "") -> str:
    """Skalare Version – nur für Einzelfälle. Für DataFrames: klassifiziere_format_vek."""
    g = genre.lower().strip()
    if g:
        for key, kat in _FORMAT_GENRE.items():
            if key in g:
                return kat
    t = titel.lower()
    for kat, muster in _FORMAT_TITEL:
        if any(m in t for m in muster):
            return kat
    return "Sonstiges"


def klassifiziere_format_vek(titel_s: pd.Series, genre_s: pd.Series) -> pd.Series:
    """Vektorisierte Formatklassifizierung – ersetzt .apply() auf dem ganzen DataFrame."""
    result = pd.Series("Sonstiges", index=titel_s.index, dtype=object)
    titel_l = titel_s.str.lower().fillna("")
    genre_l = genre_s.str.lower().fillna("")
    # Titelpattern: reversed → erste Kategorie in der Liste gewinnt (letzter Schreiber = höchste Prio)
    for kat, muster in reversed(_FORMAT_TITEL):
        pattern = "|".join(re.escape(m) for m in muster)
        result = result.mask(titel_l.str.contains(pattern, regex=True, na=False), kat)
    # Genre-Tag überschreibt Titelpattern
    for key, kat in _FORMAT_GENRE.items():
        result = result.mask(genre_l.str.contains(re.escape(key), regex=True, na=False), kat)
    return result

# ---------------------------------------------------------------------------

def _prep_sendungen(df: pd.DataFrame) -> pd.DataFrame:
    """Gemeinsame Spalten-Normalisierung für alle get_df-Varianten."""
    df = df[df["sender"].isin(RELEVANTE_SENDER)].copy()
    df["genre"]     = df["genre"].fillna("")
    df["untertitel"] = df["untertitel"].fillna("") if "untertitel" in df.columns else ""
    df["stunde"]    = pd.to_numeric(df["stunde"], errors="coerce").fillna(-1).astype(int)
    df["dauer_min"] = pd.to_numeric(df["dauer_min"], errors="coerce").fillna(30)
    df["format"]    = klassifiziere_format_vek(df["titel"], df["genre"])
    return df


@st.cache_data(ttl=300)
def get_df(tage: int | None) -> pd.DataFrame:
    """Ohne beschreibung – für Zielgruppen, Programmvielfalt, Dauerschleifen Tab 3."""
    df = lade_sendungen(tage=tage, mit_beschreibung=False)
    if df.empty:
        return df
    return _prep_sendungen(df)


@st.cache_data(ttl=300)
def get_df_voll(tage: int | None) -> pd.DataFrame:
    """Mit beschreibung – nur für Themenverteilung (Keyword-Analyse)."""
    df = lade_sendungen(tage=tage, mit_beschreibung=True)
    if df.empty:
        return df
    df = _prep_sendungen(df)
    df["beschreibung"] = df["beschreibung"].fillna("")
    return df


@st.cache_data(ttl=300)
def get_agg_df(tage: int | None) -> pd.DataFrame:
    """Vorgruppiert (sender, genre, stunde) – für Dashboard."""
    df = lade_agg(tage=tage)
    if df.empty:
        return df
    df = df[df["sender"].isin(RELEVANTE_SENDER)].copy()
    df["genre"]   = df["genre"].fillna("")
    df["stunde"]  = pd.to_numeric(df["stunde"], errors="coerce").fillna(-1).astype(int)
    df["wdh_sum"] = pd.to_numeric(df["wdh_sum"], errors="coerce").fillna(0).astype(int)
    return df


@st.cache_data(ttl=300)
def get_wdh_agg(tage: int | None) -> pd.DataFrame:
    """Wiederholungen aggregiert (sender, titel, genre, ausstrahlungen, tage_count) – für Dauerschleifen."""
    df = lade_wdh_agg(tage=tage)
    if df.empty:
        return df
    df = df[df["sender"].isin(RELEVANTE_SENDER)].copy()
    df["genre"] = df["genre"].fillna("")
    df["format"] = klassifiziere_format_vek(df["titel"], df["genre"])
    return df


@st.cache_data(ttl=300)
def get_wdh_heatmap(tage: int | None) -> pd.DataFrame:
    """Tägliche Counts (sender, titel, datum, n) – für Wiederholungs-Heatmap."""
    df = lade_wdh_heatmap(tage=tage)
    if df.empty:
        return df
    return df[df["sender"].isin(RELEVANTE_SENDER)].copy()


@st.cache_data(ttl=300)
def get_df_kompakt(tage: int | None) -> pd.DataFrame:
    """GROUP BY (sender, titel, untertitel, genre, stunde) – für Zielgruppen & Programmvielfalt.
    Spalte 'n' = Ausstrahlungen, 'dauer_min' = Summierte Minuten."""
    df = lade_sendungen_kompakt(tage=tage)
    if df.empty:
        return df
    df = df[df["sender"].isin(RELEVANTE_SENDER)].copy()
    df["genre"]      = df["genre"].fillna("")
    df["untertitel"] = df["untertitel"].fillna("")
    df["stunde"]     = pd.to_numeric(df["stunde"], errors="coerce").fillna(-1).astype(int)
    df["dauer_min"]  = pd.to_numeric(df["dauer_min"], errors="coerce").fillna(0)
    df["n"]          = pd.to_numeric(df["n"], errors="coerce").fillna(1).astype(int)
    df["format"]     = klassifiziere_format_vek(df["titel"], df["genre"])
    return df


@st.cache_data(ttl=300)
def get_datum_titel(tage: int | None) -> pd.DataFrame:
    """(datum, titel, untertitel, n) – für Themen-Zyklen."""
    return lade_datum_titel_agg(tage=tage)


@st.cache_data(ttl=300)
def get_episoden_detail(tage: int | None, suche: str, sender_tuple: tuple) -> pd.DataFrame:
    sender = list(sender_tuple) if sender_tuple else None
    return lade_episoden_detail(tage=tage, titel_suche=suche, sender=sender)


@st.cache_data(ttl=300)
def get_doku_jahre(tage: int | None) -> pd.DataFrame:
    return lade_doku_jahre(tage=tage)


@st.cache_data(ttl=300)
def get_ts_df(tage: int | None) -> pd.DataFrame:
    return lade_tagesschau(tage=tage)


def bestimme_zielgruppe_vek(df: pd.DataFrame) -> pd.Series:
    """Vektorisierte Zielgruppen-Klassifizierung."""
    stunde = df["stunde"]
    result = pd.Series("Mittleres Alter (35–49)", index=df.index, dtype=object)
    # Uhrzeit-Defaults (niedrigste Priorität)
    result = result.mask((stunde >= 6)  & (stunde < 9),  "Kinder/Jugendliche (0–17)")
    result = result.mask((stunde >= 9)  & (stunde < 12), "Senioren (65+)")
    result = result.mask((stunde >= 17) & (stunde < 20), "Best Ager (50–64)")
    result = result.mask((stunde >= 20) & (stunde < 23), "Senioren (65+)")
    # Genre-basiert
    genre_l = df["genre"].str.lower().fillna("")
    for g, gruppe in GENRE_ZIELGRUPPE.items():
        result = result.mask(genre_l.str.contains(re.escape(g.lower()), na=False), gruppe)
    # Keyword-basiert (höchste Priorität)
    beschr = df["beschreibung"].fillna("") if "beschreibung" in df.columns else ""
    combined = (df["titel"].fillna("") + " " + df["untertitel"].fillna("") + " " +
                beschr + " " + df["genre"].fillna("")).str.lower()
    for gruppe, kws in ZIELGRUPPE_KEYWORDS.items():
        pattern = "|".join(re.escape(kw) for kw in kws)
        result = result.mask(combined.str.contains(pattern, regex=True, na=False), gruppe)
    return result


def count_party_mentions(df: pd.DataFrame) -> pd.DataFrame:
    counts = defaultdict(int)
    text_cols = ["titel", "untertitel", "beschreibung"]
    for _, row in df.iterrows():
        combined = " ".join(str(row.get(c, "")) for c in text_cols)
        for party, names in PARTY_KEYWORDS.items():
            if any(n.lower() in combined.lower() for n in names):
                counts[party] += 1
    return (pd.DataFrame(list(counts.items()), columns=["Partei", "Nennungen"])
              .sort_values("Nennungen", ascending=False))


def classify_topics(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["Thema", "Sendungen"])
    beschr = df["beschreibung"].fillna("") if "beschreibung" in df.columns else ""
    combined = (df["titel"].fillna("") + " " +
                df["untertitel"].fillna("") + " " +
                beschr).str.lower()
    rows = []
    any_match = pd.Series(False, index=df.index)
    for topic, kws in TOPIC_KEYWORDS.items():
        pattern = "|".join(re.escape(kw) for kw in kws)
        matched = combined.str.contains(pattern, regex=True, na=False)
        rows.append({"Thema": topic, "Sendungen": int(matched.sum())})
        any_match |= matched
    rows.append({"Thema": "Sonstiges", "Sendungen": int((~any_match).sum())})
    return (pd.DataFrame(rows).sort_values("Sendungen", ascending=False))


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("📺 ÖRR Analyse")
    st.divider()

    seite = st.radio("Navigation", [
        "🏠 Dashboard",
        "📋 Themenverteilung",
        "👥 Zielgruppen",
        "🔁 Dauerschleifen",
        "🔀 Programmvielfalt",
        "📚 Sendungskatalog",
    ])

    st.divider()
    alle_daten = st.checkbox("Alle verfügbaren Daten", value=False)
    if alle_daten:
        tage: int | None = None
        st.caption("Gesamter Datenbankinhalt")
    else:
        tage = st.slider("Analysezeitraum (Tage)", 7, 365, 30)
    st.divider()

    stats = db_statistik()
    st.caption("**Datenbank**")
    st.caption(f"Sendungen: **{stats['sendungen_gesamt']:,}**")
    st.caption(f"Zeitraum: {stats['datum_von']} – {stats['datum_bis']}")
    st.caption(f"Letztes Update: {stats['letzter_import'][:16] if stats['letzter_import'] != '-' else '-'}")

# ---------------------------------------------------------------------------
# Seite: Dashboard
# ---------------------------------------------------------------------------

if seite == "🏠 Dashboard":
    st.title("📺 ÖRR Programm-Analyse")
    st.markdown(
        "Analysiert ARD, ZDF und weitere öffentlich-rechtliche Sender "
        "auf **Zielgruppen-Balance**, **Inhalts-Wiederholungen** und **Programmvielfalt**."
    )

    agg = get_agg_df(tage)
    if agg.empty:
        st.warning("Keine Daten in der Datenbank. Bitte zuerst Daten laden.")
        st.stop()

    total      = int(agg["n"].sum())
    n_sender   = agg["sender"].nunique()
    wdh_gesamt = int(agg["wdh_sum"].sum())
    zeitraum   = f"{tage} Tage" if tage is not None else "Alle Daten"

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Sendungen gesamt", f"{total:,}")
    col2.metric("Sender", n_sender)
    col3.metric("Analysezeitraum", zeitraum)
    col4.metric("Markierte Wiederholungen", f"{wdh_gesamt:,}")

    st.divider()
    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("Sendungen pro Sender")
        sender_counts = (agg.groupby("sender")["n"].sum()
                           .sort_values(ascending=False)
                           .reset_index())
        sender_counts.columns = ["Sender", "Sendungen"]
        fig = px.bar(sender_counts, x="Sender", y="Sendungen",
                     color="Sender", color_discrete_sequence=px.colors.qualitative.Set2)
        fig.update_layout(showlegend=False, height=350)
        st.plotly_chart(fig, use_container_width=True)

    with col_b:
        st.subheader("Genre-Verteilung")
        genre_counts = (agg[agg["genre"] != ""]
                        .groupby("genre")["n"].sum()
                        .sort_values(ascending=False)
                        .head(12)
                        .reset_index())
        genre_counts.columns = ["Genre", "Anzahl"]
        fig2 = px.pie(genre_counts, values="Anzahl", names="Genre",
                      color_discrete_sequence=px.colors.qualitative.Pastel)
        fig2.update_layout(height=350)
        st.plotly_chart(fig2, use_container_width=True)

    st.divider()
    st.subheader("Programm im Tagesverlauf (Anzahl Sendungen je Stunde)")
    stunden = (agg[agg["stunde"] >= 0]
               .groupby(["stunde", "sender"])["n"].sum()
               .reset_index())
    fig3 = px.bar(stunden, x="stunde", y="n", color="sender",
                  labels={"stunde": "Uhrzeit", "n": "Sendungen", "sender": "Sender"},
                  color_discrete_sequence=px.colors.qualitative.Set3)
    fig3.update_xaxes(tickmode="linear", dtick=1)
    st.plotly_chart(fig3, use_container_width=True)

# ---------------------------------------------------------------------------
# Seite: Themenverteilung
# ---------------------------------------------------------------------------

elif seite == "📋 Themenverteilung":
    st.title("📋 Themenverteilung")

    df = get_df_voll(tage)
    ts_df = get_ts_df(tage)

    if not df.empty:
        alle_formate_tv = sorted(df["format"].unique())
        format_wahl_tv = st.multiselect(
            "Format-Filter",
            options=alle_formate_tv,
            default=alle_formate_tv,
            key="tv_format_filter",
            help="Themenanalyse auf bestimmte Formate einschränken",
        )
        if format_wahl_tv and set(format_wahl_tv) != set(alle_formate_tv):
            df = df[df["format"].isin(format_wahl_tv)]

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("EPG-Sendungen nach Thema")
        if not df.empty:
            topic_df = classify_topics(df)
            topic_df = topic_df[topic_df["Thema"] != "Sonstiges"]
            fig = px.bar(topic_df, x="Sendungen", y="Thema", orientation="h",
                         color="Sendungen",
                         color_continuous_scale="Blues",
                         title=("Alle Daten" if tage is None else f"Letzte {tage} Tage"))
            fig.update_layout(height=450, coloraxis_showscale=False)
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.subheader("Tagesschau: Ressort-Verteilung")
        if not ts_df.empty:
            ressort = (ts_df["ressort"].value_counts()
                         .reset_index()
                         .rename(columns={"index": "Ressort", "ressort": "Artikel"}))
            ressort.columns = ["Ressort", "Artikel"]
            ressort = ressort[ressort["Ressort"] != ""]
            fig2 = px.pie(ressort.head(10), values="Artikel", names="Ressort",
                          color_discrete_sequence=px.colors.qualitative.Set2,
                          title=("Alle Daten" if tage is None else f"Letzte {tage} Tage"))
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Keine Tagesschau-Daten vorhanden.")

    if not df.empty:
        st.divider()
        st.subheader("Themen: Primetime (20–22 Uhr) vs. Randzeiten")
        pt = df[(df["stunde"] >= 20) & (df["stunde"] < 22)].copy()
        rt = df[(df["stunde"] < 20) | (df["stunde"] >= 22)].copy()

        pt_topics = classify_topics(pt)
        rt_topics = classify_topics(rt)

        merged = pd.merge(
            pt_topics.rename(columns={"Sendungen": "Primetime"}),
            rt_topics.rename(columns={"Sendungen": "Randzeit"}),
            on="Thema", how="outer"
        ).fillna(0)
        merged = merged[merged["Thema"] != "Sonstiges"]

        fig3 = go.Figure()
        fig3.add_trace(go.Bar(name="Primetime", x=merged["Thema"], y=merged["Primetime"],
                               marker_color="#C62828"))
        fig3.add_trace(go.Bar(name="Randzeit", x=merged["Thema"], y=merged["Randzeit"],
                               marker_color="#1565C0"))
        fig3.update_layout(barmode="group", height=400,
                           xaxis_tickangle=-30,
                           title="Wo werden welche Themen platziert?")
        st.plotly_chart(fig3, use_container_width=True)

# ---------------------------------------------------------------------------
# Seite: Zielgruppen
# ---------------------------------------------------------------------------

elif seite == "👥 Zielgruppen":
    st.title("👥 Zielgruppen-Analyse")
    st.markdown(
        "Vergleich zwischen dem Programmanteil der ÖRR-Sender "
        "und dem tatsächlichen Bevölkerungsanteil je Altersgruppe."
    )

    df = get_df_kompakt(tage)
    if df.empty:
        st.warning("Keine Daten vorhanden.")
        st.stop()

    df = df.copy()
    df["zielgruppe"] = bestimme_zielgruppe_vek(df)

    # dauer_min ist bereits summiert per Gruppe; für Gesamtminuten mit n gewichten nicht nötig,
    # da dauer_min = SUM(dauer_min) über alle Ausstrahlungen der Gruppe.
    zg = (df.groupby("zielgruppe")["dauer_min"]
            .sum()
            .reset_index(name="minuten"))
    zg["anteil_%"] = (zg["minuten"] / zg["minuten"].sum() * 100).round(1)

    bev_df = pd.DataFrame(list(BEVOELKERUNG.items()),
                          columns=["zielgruppe", "bev_%"])
    merged = pd.merge(zg[["zielgruppe", "anteil_%"]], bev_df,
                      on="zielgruppe", how="outer").fillna(0)
    merged["differenz_pp"] = (merged["anteil_%"] - merged["bev_%"]).round(1)
    merged = merged.sort_values("differenz_pp")

    col1, col2 = st.columns(2)
    with col1:
        fig = go.Figure()
        fig.add_trace(go.Bar(name="Programmanteil %", x=merged["zielgruppe"],
                              y=merged["anteil_%"], marker_color="#1565C0"))
        fig.add_trace(go.Bar(name="Bevölkerungsanteil %", x=merged["zielgruppe"],
                              y=merged["bev_%"], marker_color="#E65100"))
        fig.update_layout(barmode="group", height=420,
                           title="Programm vs. Bevölkerung",
                           xaxis_tickangle=-20)
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        fig2 = go.Figure(go.Bar(
            x=merged["differenz_pp"],
            y=merged["zielgruppe"],
            orientation="h",
            marker_color=["#C62828" if d > 0 else "#2E7D32" for d in merged["differenz_pp"]],
            text=[f"{d:+.1f} pp" for d in merged["differenz_pp"]],
            textposition="outside",
        ))
        fig2.add_vline(x=0, line_color="black", line_width=1)
        fig2.update_layout(height=420,
                            title="Über-/Unterrepräsentation (Prozentpunkte)",
                            xaxis_title="pp")
        st.plotly_chart(fig2, use_container_width=True)

    st.divider()
    st.subheader("Tagesverlauf: Für wen läuft was wann?")
    df_h = df[df["stunde"] >= 0]
    pivot = (df_h.groupby(["stunde", "zielgruppe"])["n"]
               .sum()
               .reset_index())
    fig3 = px.bar(pivot, x="stunde", y="n", color="zielgruppe",
                  labels={"stunde": "Uhrzeit", "n": "Sendungen", "zielgruppe": "Zielgruppe"},
                  color_discrete_sequence=px.colors.qualitative.Set2,
                  title="Sendungsanzahl je Stunde und Zielgruppe")
    fig3.update_xaxes(tickmode="linear", dtick=1)
    fig3.add_vrect(x0=20, x1=23, fillcolor="red", opacity=0.07,
                   annotation_text="Primetime", annotation_position="top left")
    st.plotly_chart(fig3, use_container_width=True)

    st.divider()
    st.subheader("Detailtabelle")
    st.dataframe(
        merged[["zielgruppe", "anteil_%", "bev_%", "differenz_pp"]]
        .rename(columns={
            "zielgruppe":   "Altersgruppe",
            "anteil_%":     "Programmanteil %",
            "bev_%":        "Bevölkerungsanteil %",
            "differenz_pp": "Differenz (pp)",
        }),
        use_container_width=True, hide_index=True,
    )

# ---------------------------------------------------------------------------
# Seite: Dauerschleifen
# ---------------------------------------------------------------------------

elif seite == "🔁 Dauerschleifen":
    st.title("🔁 Dauerschleifen & Wiederholungen")

    wdh_agg = get_wdh_agg(tage)
    if wdh_agg.empty:
        st.warning("Keine Daten vorhanden.")
        st.stop()

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Top-Wiederholungen", "Zombie-Sendungen", "Themen-Zyklen",
        "Doku-Wiederholungen", "Wiederholungs-Heatmap"
    ])

    # Nachrichten ausschließen (läuft auf kleinem agg-DataFrame → schnell)
    nachrichten_set = NACHRICHTEN_FORMATE | _NACHRICHTEN_FALLBACK
    nachrichten_pattern = "|".join(
        re.escape(n) for n in sorted(nachrichten_set, key=len, reverse=True)
    )
    is_nachrichten = wdh_agg["titel"].str.contains(
        nachrichten_pattern, case=False, na=False, regex=True
    )
    wdh_unt = wdh_agg[~is_nachrichten].copy()
    n_ausgeschlossen_titel = int(is_nachrichten.sum())

    # Format-Filter
    alle_formate = sorted(wdh_unt["format"].unique())
    format_wahl = st.multiselect(
        "Format-Filter",
        options=alle_formate,
        default=alle_formate,
        key="ds_format_filter",
        help="Analysezeitraum auf bestimmte Formate einschränken",
    )
    if format_wahl and set(format_wahl) != set(alle_formate):
        wdh_unt = wdh_unt[wdh_unt["format"].isin(format_wahl)]

    zeitraum_label = f"letzte {tage} Tage" if tage is not None else "gesamter Zeitraum"

    with tab1:
        st.subheader(f"Meistgesendete Unterhaltungsformate ({zeitraum_label})")
        st.caption(
            f"ℹ️ {n_ausgeschlossen_titel} Nachrichten-Titel (Tagesschau, heute, etc.) "
            "ausgeblendet – sie laufen erwartungsgemäß täglich."
        )
        counts = wdh_unt[wdh_unt["ausstrahlungen"] > 2].sort_values(
            "ausstrahlungen", ascending=False
        )
        top = counts.head(25)
        fig = px.bar(
            top, x="ausstrahlungen",
            y=top["titel"] + " (" + top["sender"] + ")",
            orientation="h", color="ausstrahlungen",
            color_continuous_scale="Reds",
            labels={"x": "Ausstrahlungen", "y": ""},
        )
        fig.update_layout(height=max(400, len(top) * 22),
                          coloraxis_showscale=False,
                          yaxis={"autorange": "reversed"})
        st.plotly_chart(fig, use_container_width=True)

        gesamt_min = wdh_unt["dauer_sum"].sum()
        wdh_min = wdh_unt[wdh_unt["ausstrahlungen"] > 2]["dauer_sum"].sum()
        col1, col2 = st.columns(2)
        col1.metric("Formate mit > 2 Ausstrahlungen", len(counts))
        if gesamt_min > 0:
            col2.metric("Anteil Wiederholungsformate (Unterhaltung)",
                        f"{wdh_min / gesamt_min * 100:.1f}%")

    with tab2:
        st.subheader("Zombie-Sendungen: Wie alt sind die Dauerformate?")
        aktuelles_jahr = date.today().year
        zombie_data = []
        for sendung, start_jahr in ZOMBIE_SENDUNGEN.items():
            mask = wdh_agg["titel"].str.contains(
                re.escape(sendung.split()[0]), case=False, na=False
            )
            cnt = int(wdh_agg.loc[mask, "ausstrahlungen"].sum())
            zombie_data.append({
                "Sendung":             sendung,
                "Erstausstrahlung":    start_jahr,
                "Alter (Jahre)":       aktuelles_jahr - start_jahr,
                "Aktuell im Programm": cnt,
            })
        zdf_result = pd.DataFrame(zombie_data).sort_values("Alter (Jahre)", ascending=False)
        fig = px.scatter(
            zdf_result,
            x="Alter (Jahre)", y="Aktuell im Programm",
            size="Alter (Jahre)", color="Alter (Jahre)",
            color_continuous_scale="Reds", text="Sendung",
            title="Programmformate nach Alter (Blasengröße = Alter)",
            hover_data=["Erstausstrahlung"],
        )
        fig.update_traces(textposition="top center", textfont_size=9)
        fig.add_vline(x=20, line_dash="dash", line_color="orange", annotation_text="20 Jahre")
        fig.add_vline(x=40, line_dash="dash", line_color="red", annotation_text="40 Jahre")
        fig.update_layout(height=500, coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)
        aktiv = zdf_result[zdf_result["Aktuell im Programm"] > 0]
        st.dataframe(aktiv, use_container_width=True, hide_index=True)

    with tab3:
        st.subheader("Themen-Zyklen: Wie oft wiederholt sich dasselbe Thema?")
        df_t3 = get_datum_titel(tage)
        if df_t3.empty:
            st.info("Keine Daten verfügbar.")
        else:
            combined = (df_t3["titel"].fillna("") + " " +
                        df_t3["untertitel"].fillna("")).str.lower()
            rows = []
            for thema, kws in TOPIC_KEYWORDS.items():
                pattern = "|".join(re.escape(kw) for kw in kws)
                matched = combined.str.contains(pattern, regex=True, na=False)
                if matched.any():
                    tmp = df_t3[matched][["datum", "n"]].copy()
                    tmp["thema"] = thema
                    rows.append(tmp)
            if rows:
                ts_df_local = pd.concat(rows, ignore_index=True)
                ts_df_local["datum"] = pd.to_datetime(ts_df_local["datum"], errors="coerce")
                daily = ts_df_local.groupby(["datum", "thema"])["n"].sum().reset_index()
                fig = px.line(daily, x="datum", y="n", color="thema",
                              title="Tägliche Themen-Häufigkeit",
                              labels={"datum": "Datum", "n": "Sendungen/Tag", "thema": "Thema"})
                fig.update_layout(height=450)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Keine Themen-Daten in den Titeln gefunden.")

    with tab4:
        st.subheader("Doku-Wiederholungen")
        df_doku_agg = wdh_unt[wdh_unt["format"] == "Dokumentation"].copy()

        if df_doku_agg.empty:
            st.info(
                "Keine Doku-Daten. Genre-Informationen kommen aus XMLTV – "
                "bitte einmal `fetch.py xmltv` ausführen."
            )
        else:
            st.caption(
                f"{int(df_doku_agg['ausstrahlungen'].sum()):,} Doku-Ausstrahlungen · "
                f"{df_doku_agg['sender'].nunique()} Sender · "
                f"{len(df_doku_agg):,} verschiedene Titel"
            )
            df_doku_agg["serie"] = df_doku_agg["titel"].str.extract(
                r"^([^:]+):"
            )[0].str.strip().fillna(df_doku_agg["titel"].str.strip())
            df_doku_agg["serie_clean"] = df_doku_agg["serie"].str.lower()

            s1, s2, s3, s4 = st.tabs(["Nach Sender", "Serien-Drilldown", "Themen", "Inhaltsalter"])

            with s1:
                def split_wdh(grp):
                    einmalig   = int(grp[grp["tage_count"] == 1]["tage_count"].sum())
                    wiederholt = int(grp[grp["tage_count"] > 1]["tage_count"].sum())
                    return pd.Series({"Einmalig": einmalig, "Wiederholungen": wiederholt})

                wdh_aufgeteilt = (
                    df_doku_agg.groupby("sender").apply(split_wdh).reset_index()
                )
                wdh_aufgeteilt["Gesamt"] = wdh_aufgeteilt["Einmalig"] + wdh_aufgeteilt["Wiederholungen"]
                wdh_aufgeteilt = wdh_aufgeteilt[wdh_aufgeteilt["Gesamt"] >= 3]
                wdh_aufgeteilt["Wdh.-Quote"] = (
                    wdh_aufgeteilt["Wiederholungen"] / wdh_aufgeteilt["Gesamt"] * 100
                ).round(1)
                wdh_aufgeteilt = wdh_aufgeteilt.sort_values("Wdh.-Quote", ascending=False)

                fig_stack = go.Figure()
                fig_stack.add_trace(go.Bar(
                    name="Einmalig", y=wdh_aufgeteilt["sender"],
                    x=wdh_aufgeteilt["Einmalig"], orientation="h",
                    marker_color="#1565C0", text=wdh_aufgeteilt["Einmalig"],
                    textposition="inside",
                ))
                fig_stack.add_trace(go.Bar(
                    name="Mehrfach", y=wdh_aufgeteilt["sender"],
                    x=wdh_aufgeteilt["Wiederholungen"], orientation="h",
                    marker_color="#C62828", text=wdh_aufgeteilt["Wiederholungen"],
                    textposition="inside",
                ))
                fig_stack.update_layout(
                    barmode="stack",
                    title=f"Doku-Sendungen pro Sender ({zeitraum_label})",
                    height=max(320, len(wdh_aufgeteilt) * 32),
                    yaxis={"autorange": "reversed", "title": ""},
                    xaxis={"title": "Sendetage"},
                    legend={"orientation": "h", "y": -0.15},
                )
                st.plotly_chart(fig_stack, use_container_width=True)
                st.caption("Mehrfach = derselbe Titel an mehr als einem Tag beim selben Sender.")
                st.dataframe(
                    wdh_aufgeteilt[["sender", "Gesamt", "Einmalig", "Wiederholungen", "Wdh.-Quote"]]
                    .rename(columns={"sender": "Sender", "Wdh.-Quote": "Wdh.-Quote %"}),
                    hide_index=True, use_container_width=True,
                    column_config={
                        "Wdh.-Quote %": st.column_config.ProgressColumn(
                            "Wdh.-Quote", format="%.1f%%", min_value=0, max_value=100
                        )
                    },
                )

            with s2:
                sender_liste = sorted(df_doku_agg["sender"].unique())
                sender_wahl = st.multiselect(
                    "Sender filtern", options=sender_liste, default=sender_liste,
                    key="doku_sender_filter",
                )
                df_doku_f = df_doku_agg[df_doku_agg["sender"].isin(sender_wahl)]
                serien = (
                    df_doku_f.groupby(["sender", "serie_clean"])
                    .agg(folgen=("ausstrahlungen", "sum"), serie_name=("serie", "first"))
                    .reset_index()
                    .sort_values("folgen", ascending=False)
                )
                serien = serien[serien["folgen"] > 2].copy()
                top_serien = serien.head(30)
                fig_serien = go.Figure(go.Bar(
                    y=top_serien["serie_name"] + " (" + top_serien["sender"] + ")",
                    x=top_serien["folgen"], orientation="h",
                    marker_color="#1565C0",
                    text=top_serien["folgen"].apply(lambda v: f"{int(v)}×"),
                    textposition="outside",
                ))
                fig_serien.update_layout(
                    title=f"Meistgesendete Doku-Serien ({zeitraum_label})",
                    height=max(400, len(top_serien) * 24),
                    yaxis={"autorange": "reversed", "title": ""},
                    xaxis={"title": "Ausstrahlungen"}, showlegend=False,
                )
                st.plotly_chart(fig_serien, use_container_width=True)

            with s3:
                st.markdown("#### Inhaltliche Einordnung der Dokus")
                GENRE_MAP = {
                    "dokumentation": "Dokumentation", "dokumentarfilm": "Dokumentation",
                    "doku": "Dokumentation", "geschichte": "Geschichte",
                    "natur und tiere": "Natur & Tiere", "natur": "Natur & Tiere",
                    "tierdokumentation": "Natur & Tiere", "wissen": "Wissenschaft",
                    "wissenschaft": "Wissenschaft", "reisen": "Reisen & Kultur",
                    "reise": "Reisen & Kultur", "kultur": "Reisen & Kultur",
                    "biografie": "Biografie", "politik": "Politik & Gesellschaft",
                    "gesellschaft": "Politik & Gesellschaft", "reportage": "Reportage",
                    "magazin": "Magazin",
                }
                TITEL_THEMEN = {
                    "Geschichte":    ["weltkrieg", "nationalsozialismus", "ddr ", "holocaust",
                                      "antike", "mittelalter", "terra x history", "zdf history",
                                      "kaiserreich", "weimarer republik"],
                    "Natur & Tiere": ["terra x", "universum natur", "wildes", "natur und tiere",
                                      "tierfilm", "planet erde", "unsere erde"],
                    "Wissenschaft":  ["leschs kosmos", "raumfahrt", "quantenphysik",
                                      "künstliche intelligenz", "klimaforschung",
                                      "genforschung", "universum wissen"],
                    "Verbrechen":    ["serienmörder", "kaltblütig", "true crime",
                                      "mordfall", "vermisst", "kriminalfall"],
                    "Reisen & Kultur": ["mit dem zug", "traumziele", "fernweh",
                                        "land und leute", "zu gast in"],
                    "Politik":       ["parlamentarismus", "bundestagswahl",
                                      "flüchtlingskrise", "nato-gipfel"],
                }

                def klassifiziere(row):
                    genre_raw = str(row.get("genre", "")).lower().strip()
                    if genre_raw:
                        for key, kat in GENRE_MAP.items():
                            if key in genre_raw:
                                return kat, "genre"
                    for thema, kws in TITEL_THEMEN.items():
                        if any(kw in str(row.get("titel", "")).lower() for kw in kws):
                            return thema, "titel"
                    return "Nicht klassifiziert", "keine"

                sender_filter = st.multiselect(
                    "Sender filtern",
                    options=sorted(df_doku_agg["sender"].unique()),
                    default=sorted(df_doku_agg["sender"].unique()),
                    key="doku_themen_sender",
                )
                df_themen = df_doku_agg[df_doku_agg["sender"].isin(sender_filter)].copy()
                df_themen[["thema", "quelle_klass"]] = df_themen.apply(
                    klassifiziere, axis=1, result_type="expand"
                )
                n_ges = len(df_themen)
                n_klass = (df_themen["thema"] != "Nicht klassifiziert").sum()
                st.caption(
                    f"{n_klass} von {n_ges} Titeln klassifiziert ({n_klass/n_ges*100:.0f}%) · "
                    f"davon {(df_themen['quelle_klass']=='genre').sum()} per Genre-Tag, "
                    f"{(df_themen['quelle_klass']=='titel').sum()} per Titel"
                )
                df_klass = df_themen[df_themen["thema"] != "Nicht klassifiziert"]
                if df_klass.empty:
                    st.warning(
                        "Zu wenige Genre-Tags in den Daten. "
                        "Phoenix und tagesschau24 liefern keine Genre-Metadaten aus xmltv.info."
                    )
                else:
                    thema_gesamt = (
                        df_klass.groupby("thema")["ausstrahlungen"].sum()
                        .reset_index(name="Anzahl").sort_values("Anzahl", ascending=False)
                    )
                    col_donut, col_table = st.columns([1, 1])
                    with col_donut:
                        fig_donut = px.pie(
                            thema_gesamt, values="Anzahl", names="thema", hole=0.45,
                            title="Themenverteilung gesamt",
                            color_discrete_sequence=px.colors.qualitative.Set2,
                        )
                        fig_donut.update_traces(textposition="outside", textinfo="percent+label")
                        fig_donut.update_layout(showlegend=False, height=380)
                        st.plotly_chart(fig_donut, use_container_width=True)
                    with col_table:
                        st.dataframe(
                            thema_gesamt.rename(columns={"thema": "Thema", "Anzahl": "Ausstrahlungen"}),
                            hide_index=True, use_container_width=True,
                        )
                    st.divider()
                    sender_mit_daten = (
                        df_klass.groupby("sender")["ausstrahlungen"].sum()
                        [lambda s: s >= 5].index.tolist()
                    )
                    if sender_mit_daten:
                        st.markdown("#### Themen pro Sender")
                        pivot = (
                            df_klass[df_klass["sender"].isin(sender_mit_daten)]
                            .groupby(["sender", "thema"])["ausstrahlungen"].sum()
                            .reset_index(name="n")
                            .pivot(index="sender", columns="thema", values="n").fillna(0)
                        )
                        pivot_pct = pivot.div(pivot.sum(axis=1), axis=0) * 100
                        fig_heat = px.imshow(
                            pivot_pct.round(1), text_auto=".0f", aspect="auto",
                            color_continuous_scale="Blues",
                            title="Themenanteil pro Sender (%, Zeile = 100%)",
                            labels={"color": "%"},
                        )
                        fig_heat.update_layout(
                            height=max(300, len(pivot_pct) * 40),
                            xaxis_title="", yaxis_title="", coloraxis_showscale=False,
                        )
                        st.plotly_chart(fig_heat, use_container_width=True)
                    else:
                        st.info("Zu wenige klassifizierte Sendungen pro Sender für Heatmap.")
                    st.divider()
                    st.markdown("#### Sendungen je Thema")
                    thema_wahl = st.selectbox("Thema", options=thema_gesamt["thema"].tolist())
                    df_drill = (
                        df_klass[df_klass["thema"] == thema_wahl]
                        [["sender", "titel", "genre", "ausstrahlungen", "tage_count"]]
                        .sort_values(["sender", "ausstrahlungen"], ascending=[True, False])
                    )
                    st.dataframe(
                        df_drill.rename(columns={
                            "sender": "Sender", "titel": "Titel", "genre": "Genre",
                            "ausstrahlungen": "Ausstrahlungen", "tage_count": "Sendetage",
                        }),
                        hide_index=True, use_container_width=True,
                    )

            with s4:
                st.subheader("Inhaltsalter: Wie alt sind die gesendeten Dokus?")
                st.caption(
                    "Produktionsjahr aus XMLTV-Metadaten. "
                    "Nur Sendungen mit vorhandenem prod_jahr-Tag werden berücksichtigt."
                )
                dj = get_doku_jahre(tage)
                if dj.empty:
                    st.info(
                        "Keine Produktionsjahr-Daten vorhanden. "
                        "Bitte `fetch.py xmltv` ausführen — "
                        "ARD-Scraping liefert kein prod_jahr."
                    )
                else:
                    aktuelles_jahr = date.today().year
                    # Sender-Filter
                    dj_sender = sorted(dj["sender"].unique())
                    dj_sender_wahl = st.multiselect(
                        "Sender", options=dj_sender, default=dj_sender,
                        key="dj_sender",
                    )
                    dj_f = dj[dj["sender"].isin(dj_sender_wahl)].copy()

                    # Alters-Kategorien
                    def alters_kat(jahr):
                        alter = aktuelles_jahr - jahr
                        if alter <= 1:  return "Neu (≤ 1 Jahr)"
                        if alter <= 3:  return "Aktuell (2–3 Jahre)"
                        if alter <= 7:  return "Mittel (4–7 Jahre)"
                        if alter <= 15: return "Älter (8–15 Jahre)"
                        return "Alt (> 15 Jahre)"

                    KAT_ORDER = ["Neu (≤ 1 Jahr)", "Aktuell (2–3 Jahre)",
                                 "Mittel (4–7 Jahre)", "Älter (8–15 Jahre)", "Alt (> 15 Jahre)"]
                    KAT_FARBEN = {
                        "Neu (≤ 1 Jahr)":      "#2E7D32",
                        "Aktuell (2–3 Jahre)":  "#66BB6A",
                        "Mittel (4–7 Jahre)":   "#F9A825",
                        "Älter (8–15 Jahre)":   "#EF6C00",
                        "Alt (> 15 Jahre)":     "#C62828",
                    }
                    dj_f["kategorie"] = dj_f["jahr"].apply(alters_kat)
                    dj_f["kategorie"] = pd.Categorical(
                        dj_f["kategorie"], categories=KAT_ORDER, ordered=True
                    )

                    col_dj1, col_dj2 = st.columns(2)

                    with col_dj1:
                        st.markdown("#### Altersverteilung gesamt")
                        kat_sum = (
                            dj_f.groupby("kategorie", observed=True)["n"]
                            .sum().reset_index()
                        )
                        fig_kat = px.pie(
                            kat_sum, values="n", names="kategorie",
                            color="kategorie",
                            color_discrete_map=KAT_FARBEN,
                            category_orders={"kategorie": KAT_ORDER},
                            hole=0.4,
                        )
                        fig_kat.update_traces(textposition="outside", textinfo="percent+label")
                        fig_kat.update_layout(showlegend=False, height=360)
                        st.plotly_chart(fig_kat, use_container_width=True)

                    with col_dj2:
                        st.markdown("#### Altersverteilung pro Sender")
                        sender_kat = (
                            dj_f.groupby(["sender", "kategorie"], observed=True)["n"]
                            .sum().reset_index()
                            .pivot(index="sender", columns="kategorie", values="n")
                            .fillna(0)
                        )
                        sender_kat_pct = sender_kat.div(sender_kat.sum(axis=1), axis=0) * 100
                        fig_sk = go.Figure()
                        for kat in KAT_ORDER:
                            if kat not in sender_kat_pct.columns:
                                continue
                            fig_sk.add_trace(go.Bar(
                                name=kat,
                                y=sender_kat_pct.index,
                                x=sender_kat_pct[kat].round(1),
                                orientation="h",
                                marker_color=KAT_FARBEN[kat],
                                text=sender_kat_pct[kat].apply(
                                    lambda v: f"{v:.0f}%" if v >= 8 else ""
                                ),
                                textposition="inside",
                            ))
                        fig_sk.update_layout(
                            barmode="stack",
                            height=max(300, len(sender_kat_pct) * 36),
                            xaxis={"title": "Anteil (%)", "range": [0, 100]},
                            yaxis={"title": "", "autorange": "reversed"},
                            legend={"orientation": "h", "y": -0.2},
                        )
                        st.plotly_chart(fig_sk, use_container_width=True)

                    st.divider()
                    st.markdown("#### Produktionsjahr-Verlauf")
                    jahres_pivot = (
                        dj_f.groupby(["jahr", "sender"])["n"].sum()
                        .reset_index()
                    )
                    fig_trend = px.bar(
                        jahres_pivot, x="jahr", y="n", color="sender",
                        labels={"jahr": "Produktionsjahr", "n": "Ausstrahlungen", "sender": "Sender"},
                        title="Wann wurden die gesendeten Dokus produziert?",
                        color_discrete_sequence=px.colors.qualitative.Set2,
                    )
                    fig_trend.update_layout(height=380, barmode="stack")
                    st.plotly_chart(fig_trend, use_container_width=True)

    with tab5:
        st.subheader("Wiederholungs-Heatmap")
        st.caption(
            "Zeigt für jeden Titel wann und wie oft er ausgestrahlt wurde. "
            "Durchgehend gefärbte Zeilen = Dauerschleifen."
        )
        hm_raw = get_wdh_heatmap(tage)
        # Titel-Filter: nur was nach Nachrichten+Format-Filter noch in wdh_unt ist
        hm_unt = hm_raw.merge(
            wdh_unt[["sender", "titel"]].drop_duplicates(),
            on=["sender", "titel"], how="inner",
        )

        col_f1, col_f2, col_f3 = st.columns([2, 2, 1])
        with col_f1:
            sender_alle = sorted(hm_unt["sender"].unique())
            sender_wahl_hm = st.multiselect(
                "Sender", sender_alle, default=sender_alle[:5], key="hm_sender"
            )
        with col_f2:
            min_ausstr = st.slider("Mindestanzahl Ausstrahlungen", 2, 20, 5, key="hm_min")
        with col_f3:
            top_n = st.slider("Top N Titel", 10, 60, 30, key="hm_topn")

        if not sender_wahl_hm:
            st.info("Bitte mindestens einen Sender auswählen.")
        else:
            df_hm = hm_unt[hm_unt["sender"].isin(sender_wahl_hm)].copy()
            df_hm["datum"] = pd.to_datetime(df_hm["datum"], errors="coerce")
            df_hm = df_hm.dropna(subset=["datum"])
            titel_counts = df_hm.groupby("titel")["n"].sum()
            titel_relevant = titel_counts[titel_counts >= min_ausstr].nlargest(top_n).index
            df_hm = df_hm[df_hm["titel"].isin(titel_relevant)]

            if df_hm.empty:
                st.info("Keine Daten für diese Filtereinstellungen.")
            else:
                df_hm["label"] = df_hm.apply(
                    lambda r: f"{r['titel']} ({r['sender']})"
                    if len(sender_wahl_hm) > 1 else r["titel"], axis=1
                )
                pivot = (
                    df_hm.pivot_table(index="label", columns="datum",
                                      values="n", aggfunc="sum").fillna(0)
                )
                pivot = pivot.loc[pivot.sum(axis=1).sort_values(ascending=False).index]
                datum_labels = [d.strftime("%d.%m") for d in pivot.columns]
                fig = go.Figure(go.Heatmap(
                    z=pivot.values, x=datum_labels, y=pivot.index.tolist(),
                    colorscale=[[0.0, "#f5f5f5"], [0.01, "#ffccbc"],
                                [0.3, "#ef9a9a"], [0.6, "#e53935"], [1.0, "#7f0000"]],
                    hovertemplate="<b>%{y}</b><br>Datum: %{x}<br>Ausstrahlungen: %{z}<extra></extra>",
                    showscale=True, colorbar={"title": "Ausstrahlungen/Tag"},
                    xgap=1, ygap=1,
                ))
                fig.update_layout(
                    height=max(400, len(pivot) * 22),
                    xaxis={"title": "", "tickangle": -45, "tickfont": {"size": 10}},
                    yaxis={"title": "", "tickfont": {"size": 10}, "autorange": "reversed"},
                    margin={"l": 280, "r": 20, "t": 20, "b": 80},
                )
                st.plotly_chart(fig, use_container_width=True)
                zusammenfassung = (
                    df_hm.groupby("label")
                    .agg(Gesamt=("n", "sum"), Tage=("datum", "nunique"),
                         Erster=("datum", "min"), Letzter=("datum", "max"))
                    .reset_index().sort_values("Gesamt", ascending=False)
                    .rename(columns={"label": "Titel"})
                )
                zusammenfassung["Ø pro Tag"] = (
                    zusammenfassung["Gesamt"] / zusammenfassung["Tage"]
                ).round(1)
                zusammenfassung["Erster"]  = zusammenfassung["Erster"].dt.strftime("%d.%m.")
                zusammenfassung["Letzter"] = zusammenfassung["Letzter"].dt.strftime("%d.%m.")
                st.dataframe(
                    zusammenfassung, hide_index=True, use_container_width=True,
                    column_config={
                        "Gesamt": st.column_config.NumberColumn("Gesamt", format="%d ×"),
                        "Ø pro Tag": st.column_config.NumberColumn(format="%.1f ×/Tag"),
                    },
                )

# ---------------------------------------------------------------------------
# Seite: Programmvielfalt
# ---------------------------------------------------------------------------

elif seite == "🔀 Programmvielfalt":
    st.title("🔀 Programmvielfalt")
    st.markdown(
        "Wie vielfältig ist das Programm der einzelnen Sender wirklich? "
        "Ein Sender der 500 Sendungen ausstrahlt aber nur 50 verschiedene Titel "
        "hat, sendet zu 90% Wiederholungen."
    )

    df = get_df_kompakt(tage)
    if df.empty:
        st.warning("Keine Daten vorhanden.")
        st.stop()

    # Ohne Nachrichten für Vielfalt/Treemap (format-Spalte kommt aus get_df_kompakt)
    zeitraum_label_pv = "Alle Daten" if tage is None else f"letzte {tage} Tage"
    df_unt = df[df["format"] != "Nachrichten"].copy()

    vtab1, vtab2, vtab3 = st.tabs([
        "Vielfältigkeitsindex", "Formate pro Sender", "Titel-Treemap"
    ])

    with vtab1:
        st.subheader(f"Vielfältigkeitsindex pro Sender ({zeitraum_label_pv})")
        st.caption(
            "Index = Anteil unique Titel an allen Ausstrahlungen. "
            "100% = jede Sendung einmalig. 20% = 80% des Programms sind Wiederholungen."
        )

        # n = Ausstrahlungen je Gruppe; ausstrahlungen = Summe, unique_titel = Anzahl distinkter Titel
        vielfalt = (
            df_unt.groupby("sender")
            .agg(
                ausstrahlungen=("n", "sum"),
                unique_titel=("titel", "nunique"),
            )
            .reset_index()
        )
        vielfalt = vielfalt[vielfalt["ausstrahlungen"] >= 10]
        vielfalt["vielfalt_pct"] = (
            vielfalt["unique_titel"] / vielfalt["ausstrahlungen"] * 100
        ).round(1)
        vielfalt["wdh_pct"] = (100 - vielfalt["vielfalt_pct"]).round(1)
        vielfalt = vielfalt.sort_values("vielfalt_pct", ascending=True)

        # Farbe: grün = vielfältig, rot = repetitiv
        colors = vielfalt["vielfalt_pct"].apply(
            lambda v: "#2E7D32" if v >= 70 else "#F9A825" if v >= 40 else "#C62828"
        )

        fig_vf = go.Figure(go.Bar(
            x=vielfalt["vielfalt_pct"],
            y=vielfalt["sender"],
            orientation="h",
            marker_color=colors,
            text=vielfalt.apply(
                lambda r: f"{r['vielfalt_pct']:.0f}%  "
                          f"({int(r['unique_titel'])} Titel / {int(r['ausstrahlungen'])} Ausstr.)",
                axis=1,
            ),
            textposition="outside",
            hovertemplate=(
                "<b>%{y}</b><br>"
                "Vielfalt: %{x:.1f}%<br>"
                "<extra></extra>"
            ),
        ))
        fig_vf.add_vline(x=70, line_dash="dash", line_color="#2E7D32",
                         annotation_text="70% (vielfältig)",
                         annotation_position="top right")
        fig_vf.add_vline(x=40, line_dash="dash", line_color="#F9A825",
                         annotation_text="40%",
                         annotation_position="top right")
        fig_vf.update_layout(
            xaxis={"title": "Vielfältigkeitsindex (%)", "range": [0, 115]},
            yaxis={"title": ""},
            height=max(350, len(vielfalt) * 30),
            showlegend=False,
        )
        st.plotly_chart(fig_vf, use_container_width=True)

        # Tabelle
        st.dataframe(
            vielfalt[["sender", "ausstrahlungen", "unique_titel",
                       "vielfalt_pct", "wdh_pct"]]
            .sort_values("vielfalt_pct", ascending=False)
            .rename(columns={
                "sender":         "Sender",
                "ausstrahlungen": "Ausstrahlungen",
                "unique_titel":   "Unique Titel",
                "vielfalt_pct":   "Vielfalt %",
                "wdh_pct":        "Wiederholungs-%",
            }),
            hide_index=True,
            use_container_width=True,
            column_config={
                "Vielfalt %": st.column_config.ProgressColumn(
                    format="%.1f%%", min_value=0, max_value=100
                ),
                "Wiederholungs-%": st.column_config.ProgressColumn(
                    format="%.1f%%", min_value=0, max_value=100
                ),
            },
        )

    with vtab2:
        st.subheader(f"Formate pro Sender ({zeitraum_label_pv})")
        st.caption(
            "Klassifizierung basiert auf Genre-Tag (XMLTV) und Titelpattern. "
            "Nachrichten sind hier nicht enthalten — nur Unterhaltungs-/Infoprogramm."
        )

        sender_fmt = st.multiselect(
            "Sender",
            options=sorted(df_unt["sender"].unique()),
            default=sorted(df_unt["sender"].unique()),
            key="fmt_sender",
        )
        df_fmt = df_unt[df_unt["sender"].isin(sender_fmt)]

        fmt_pivot = (
            df_fmt.groupby(["sender", "format"])["n"]
            .sum()
            .reset_index()
            .pivot(index="sender", columns="format", values="n")
            .fillna(0)
        )
        # Zeilenprozent
        fmt_pct = fmt_pivot.div(fmt_pivot.sum(axis=1), axis=0) * 100

        FORMAT_FARBEN = {
            "Nachrichten":      "#546E7A",
            "Magazin/Regional": "#78909C",
            "Talkshow":         "#7B1FA2",
            "Quiz/Show":        "#F9A825",
            "Soap":             "#E91E63",
            "Serie/Krimi":      "#1565C0",
            "Serie":            "#1976D2",
            "Dokumentation":    "#2E7D32",
            "Sport":            "#00838F",
            "Kinder":           "#FF6F00",
            "Unterhaltung":     "#6D4C41",
            "Sonstiges":        "#BDBDBD",
        }

        # Gestapeltes 100%-Balkendiagramm
        fig_fmt = go.Figure()
        for fmt in fmt_pct.columns:
            fig_fmt.add_trace(go.Bar(
                name=fmt,
                y=fmt_pct.index,
                x=fmt_pct[fmt].round(1),
                orientation="h",
                marker_color=FORMAT_FARBEN.get(fmt, "#BDBDBD"),
                text=fmt_pct[fmt].apply(lambda v: f"{v:.0f}%" if v >= 5 else ""),
                textposition="inside",
                hovertemplate=f"<b>{fmt}</b><br>%{{y}}: %{{x:.1f}}%<extra></extra>",
            ))
        fig_fmt.update_layout(
            barmode="stack",
            title="Programmstruktur pro Sender (ohne Nachrichten)",
            height=max(350, len(fmt_pct) * 35),
            xaxis={"title": "Anteil (%)", "range": [0, 100]},
            yaxis={"title": "", "autorange": "reversed"},
            legend={"orientation": "h", "y": -0.2, "x": 0},
        )
        st.plotly_chart(fig_fmt, use_container_width=True)

        # Auch als absolute Zahlen + Heatmap
        st.markdown("#### Absolute Zahlen")
        fmt_abs = fmt_pivot.astype(int).reset_index()
        st.dataframe(fmt_abs.rename(columns={"sender": "Sender"}),
                     hide_index=True, use_container_width=True)

    with vtab3:
        st.subheader("Titel-Treemap")
        st.caption(
            "Kachelgröße = Ausstrahlungshäufigkeit. "
            "Große Kacheln = Sendungen die das Programm dominieren."
        )

        col_s1, col_s2 = st.columns([3, 1])
        with col_s1:
            sender_tm = st.multiselect(
                "Sender",
                options=sorted(df_unt["sender"].unique()),
                default=sorted(df_unt["sender"].unique())[:6],
                key="tm_sender",
            )
        with col_s2:
            top_tm = st.slider("Top N Titel", 20, 100, 40, key="tm_topn")

        if not sender_tm:
            st.info("Bitte Sender auswählen.")
        else:
            df_tm = df_unt[df_unt["sender"].isin(sender_tm)]
            tm_counts = (
                df_tm.groupby(["sender", "titel"])["n"]
                .sum()
                .reset_index(name="ausstrahlungen")
                .sort_values("ausstrahlungen", ascending=False)
                .head(top_tm)
            )

            if tm_counts.empty:
                st.info("Keine Daten.")
            else:
                fig_tm = px.treemap(
                    tm_counts,
                    path=["sender", "titel"],
                    values="ausstrahlungen",
                    color="ausstrahlungen",
                    color_continuous_scale=["#e3f2fd", "#1565C0", "#7f0000"],
                    title=f"Top {top_tm} Titel nach Ausstrahlungshäufigkeit",
                    hover_data={"ausstrahlungen": True},
                )
                fig_tm.update_traces(
                    texttemplate="<b>%{label}</b><br>%{value}×",
                    textfont_size=11,
                )
                fig_tm.update_layout(
                    height=600,
                    coloraxis_colorbar={"title": "Ausstrahlungen"},
                    margin={"t": 40, "l": 10, "r": 10, "b": 10},
                )
                st.plotly_chart(fig_tm, use_container_width=True)

# ---------------------------------------------------------------------------
# Seite: Sendungskatalog
# ---------------------------------------------------------------------------

elif seite == "📚 Sendungskatalog":
    st.title("📚 Sendungskatalog")
    st.markdown(
        "Alle Sendungen nach Format und Genre — mit Suche und Detailfiltern."
    )

    kat = get_wdh_agg(tage)
    if kat.empty:
        st.warning("Keine Daten vorhanden.")
        st.stop()

    zeitraum_label_sk = "Alle Daten" if tage is None else f"letzte {tage} Tage"

    # ── Suchleiste ──────────────────────────────────────────────────────────
    suche = st.text_input(
        "🔍 Sendung suchen",
        placeholder="z. B. Tatort, Terra X, Tagesschau …",
        label_visibility="collapsed",
    )

    # ── Filter-Zeile ────────────────────────────────────────────────────────
    fc1, fc2, fc3 = st.columns([2, 2, 1])
    with fc1:
        alle_formate_sk = sorted(kat["format"].unique())
        format_wahl_sk = st.multiselect(
            "Format", options=alle_formate_sk, default=alle_formate_sk,
            key="sk_format",
        )
    with fc2:
        alle_sender_sk = sorted(kat["sender"].unique())
        sender_wahl_sk = st.multiselect(
            "Sender", options=alle_sender_sk, default=alle_sender_sk,
            key="sk_sender",
        )
    with fc3:
        min_ausstr_sk = st.number_input(
            "Min. Ausstrahlungen", min_value=1, value=1, step=1, key="sk_min",
        )

    # ── Filtern ─────────────────────────────────────────────────────────────
    df_sk = kat.copy()
    if format_wahl_sk and set(format_wahl_sk) != set(alle_formate_sk):
        df_sk = df_sk[df_sk["format"].isin(format_wahl_sk)]
    if sender_wahl_sk and set(sender_wahl_sk) != set(alle_sender_sk):
        df_sk = df_sk[df_sk["sender"].isin(sender_wahl_sk)]
    if min_ausstr_sk > 1:
        df_sk = df_sk[df_sk["ausstrahlungen"] >= min_ausstr_sk]
    if suche.strip():
        mask = df_sk["titel"].str.contains(re.escape(suche.strip()), case=False, na=False)
        df_sk = df_sk[mask]

    st.caption(
        f"{len(df_sk):,} Titel · {int(df_sk['ausstrahlungen'].sum()):,} Ausstrahlungen "
        f"· {zeitraum_label_sk}"
    )

    # ── Tabs ────────────────────────────────────────────────────────────────
    if suche.strip():
        # Im Suchmodus: Übersicht + Episodenliste
        st.subheader(f'Suchergebnisse für "{suche.strip()}"')
        if df_sk.empty:
            st.info("Keine Sendungen gefunden.")
        else:
            st.dataframe(
                df_sk[["sender", "titel", "genre", "format",
                        "ausstrahlungen", "tage_count", "erst_datum", "letzt_datum",
                        "dauer_sum"]]
                .sort_values("ausstrahlungen", ascending=False)
                .rename(columns={
                    "sender": "Sender", "titel": "Titel", "genre": "Genre",
                    "format": "Format", "ausstrahlungen": "Ausstr.",
                    "tage_count": "Sendetage", "erst_datum": "Erstes",
                    "letzt_datum": "Letztes",
                    "dauer_sum": "Ges.-Min.",
                }),
                hide_index=True, use_container_width=True,
                column_config={
                    "Ausstr.": st.column_config.NumberColumn(format="%d ×"),
                    "Ges.-Min.": st.column_config.NumberColumn(
                        "Gesamt (min)", format="%d min"
                    ),
                },
            )

            # ── Episodendetails (mit Beschreibung + Produktionsjahr) ────────
            st.divider()
            sender_filter_tuple = tuple(sender_wahl_sk) if sender_wahl_sk else ()
            eps = get_episoden_detail(tage, suche.strip(), sender_filter_tuple)

            if eps.empty:
                st.caption(
                    "Keine Episodenbeschreibungen verfügbar — "
                    "Beschreibungen kommen aus XMLTV-Daten (fetch.py xmltv)."
                )
            else:
                eps["prod_jahr"] = pd.to_numeric(eps["prod_jahr"], errors="coerce")
                n_mit_jahr = eps["prod_jahr"].notna().sum()

                col_ep1, col_ep2 = st.columns([3, 2])

                with col_ep1:
                    st.subheader(f"Episoden mit Inhaltsbeschreibung ({len(eps):,})")

                    # Produktionsjahr-Filter
                    if n_mit_jahr > 0:
                        jahre_valid = eps["prod_jahr"].dropna().astype(int)
                        j_min, j_max = int(jahre_valid.min()), int(jahre_valid.max())
                        if j_min < j_max:
                            jahr_range = st.slider(
                                "Produktionsjahr",
                                j_min, j_max, (j_min, j_max),
                                key="sk_jahr_range",
                            )
                            eps = eps[
                                eps["prod_jahr"].isna() |
                                eps["prod_jahr"].between(jahr_range[0], jahr_range[1])
                            ]

                    for _, row in eps.head(50).iterrows():
                        jahr_str = (
                            f"  ·  Prod. {int(row['prod_jahr'])}"
                            if pd.notna(row["prod_jahr"]) else ""
                        )
                        ausstr_str = f"  ·  {int(row['ausstrahlungen'])}× ausgestrahlt"
                        datum_str  = f"  ·  zuletzt {row['letzt_datum']}"
                        with st.expander(
                            f"**{row['titel']}**"
                            + (f" — {row['untertitel']}" if row["untertitel"] else "")
                            + f"  [{row['sender']}{jahr_str}{ausstr_str}{datum_str}]"
                        ):
                            if row["beschreibung"]:
                                st.write(row["beschreibung"])
                            else:
                                st.caption("Keine Beschreibung vorhanden.")
                    if len(eps) > 50:
                        st.caption(f"… {len(eps) - 50} weitere Episoden nicht angezeigt.")

                with col_ep2:
                    if n_mit_jahr >= 3:
                        st.subheader("Produktionsjahr-Verteilung")
                        jahr_counts = (
                            eps["prod_jahr"].dropna().astype(int)
                            .value_counts().sort_index()
                            .reset_index()
                        )
                        jahr_counts.columns = ["Jahr", "Episoden"]
                        aktuelles_jahr = date.today().year
                        jahr_counts["Alter"] = aktuelles_jahr - jahr_counts["Jahr"]
                        fig_jahre = px.bar(
                            jahr_counts, x="Jahr", y="Episoden",
                            color="Alter",
                            color_continuous_scale=["#2E7D32", "#F9A825", "#C62828"],
                            labels={"Jahr": "Produktionsjahr", "Episoden": "Folgen"},
                            title="Wie neu ist der Inhalt?",
                        )
                        fig_jahre.update_layout(
                            height=380,
                            coloraxis_colorbar={"title": "Alter (J.)"},
                        )
                        st.plotly_chart(fig_jahre, use_container_width=True)

                        neu = (eps["prod_jahr"] >= aktuelles_jahr - 2).sum()
                        alt = (eps["prod_jahr"] < aktuelles_jahr - 5).sum()
                        st.metric("Folgen ≤ 2 Jahre alt", int(neu))
                        st.metric("Folgen > 5 Jahre alt", int(alt))
                    else:
                        st.caption("Zu wenige Produktionsjahr-Daten für Diagramm.")
    else:
        ktab1, ktab2, ktab3 = st.tabs(["Format-Übersicht", "Genre-Karte", "Katalog"])

        with ktab1:
            col_a, col_b = st.columns(2)

            with col_a:
                st.subheader("Unique Titel pro Format")
                fmt_titel = (
                    df_sk.groupby("format")
                    .agg(titel_count=("titel", "nunique"),
                         ausstr_sum=("ausstrahlungen", "sum"))
                    .reset_index()
                    .sort_values("ausstr_sum", ascending=False)
                )
                fig_fmt = go.Figure()
                fig_fmt.add_trace(go.Bar(
                    name="Unique Titel",
                    x=fmt_titel["format"], y=fmt_titel["titel_count"],
                    marker_color="#1565C0",
                    text=fmt_titel["titel_count"],
                    textposition="outside",
                ))
                fig_fmt.add_trace(go.Bar(
                    name="Ausstrahlungen",
                    x=fmt_titel["format"], y=fmt_titel["ausstr_sum"],
                    marker_color="#ef9a9a", opacity=0.6,
                    text=fmt_titel["ausstr_sum"].apply(lambda v: f"{int(v):,}"),
                    textposition="outside",
                    yaxis="y2",
                ))
                fig_fmt.update_layout(
                    barmode="group",
                    height=420,
                    yaxis={"title": "Unique Titel"},
                    yaxis2={"title": "Ausstrahlungen", "overlaying": "y",
                            "side": "right", "showgrid": False},
                    legend={"orientation": "h", "y": -0.2},
                    xaxis_tickangle=-30,
                )
                st.plotly_chart(fig_fmt, use_container_width=True)

            with col_b:
                st.subheader("Wiederholungsquote pro Format")
                fmt_wdh = fmt_titel.copy()
                fmt_wdh["wdh_quote"] = (
                    (fmt_wdh["ausstr_sum"] - fmt_wdh["titel_count"])
                    / fmt_wdh["ausstr_sum"].clip(lower=1) * 100
                ).round(1).clip(lower=0)
                fmt_wdh = fmt_wdh.sort_values("wdh_quote", ascending=True)
                colors_wdh = fmt_wdh["wdh_quote"].apply(
                    lambda v: "#2E7D32" if v < 40 else "#F9A825" if v < 70 else "#C62828"
                )
                fig_wdh = go.Figure(go.Bar(
                    x=fmt_wdh["wdh_quote"], y=fmt_wdh["format"],
                    orientation="h",
                    marker_color=colors_wdh,
                    text=fmt_wdh["wdh_quote"].apply(lambda v: f"{v:.0f}%"),
                    textposition="outside",
                ))
                fig_wdh.add_vline(x=50, line_dash="dash", line_color="gray")
                fig_wdh.update_layout(
                    height=420,
                    xaxis={"title": "Wiederholungsquote (%)", "range": [0, 105]},
                    yaxis={"title": ""},
                    showlegend=False,
                )
                st.plotly_chart(fig_wdh, use_container_width=True)

            st.divider()
            st.subheader("Sendungen pro Sender & Format")
            sf_pivot = (
                df_sk.groupby(["sender", "format"])["ausstrahlungen"]
                .sum()
                .reset_index()
                .pivot(index="sender", columns="format", values="ausstrahlungen")
                .fillna(0)
            )
            sf_pct = sf_pivot.div(sf_pivot.sum(axis=1), axis=0) * 100
            fig_sf = go.Figure()
            FORMAT_FARBEN_SK = {
                "Nachrichten": "#546E7A", "Magazin/Regional": "#78909C",
                "Talkshow": "#7B1FA2", "Quiz/Show": "#F9A825",
                "Soap": "#E91E63", "Serie/Krimi": "#1565C0", "Serie": "#1976D2",
                "Dokumentation": "#2E7D32", "Sport": "#00838F",
                "Kinder": "#FF6F00", "Unterhaltung": "#6D4C41",
                "Sonstiges": "#BDBDBD",
            }
            for fmt in sf_pct.columns:
                fig_sf.add_trace(go.Bar(
                    name=fmt, y=sf_pct.index, x=sf_pct[fmt].round(1),
                    orientation="h",
                    marker_color=FORMAT_FARBEN_SK.get(fmt, "#BDBDBD"),
                    text=sf_pct[fmt].apply(lambda v: f"{v:.0f}%" if v >= 5 else ""),
                    textposition="inside",
                    hovertemplate=f"<b>{fmt}</b><br>%{{y}}: %{{x:.1f}}%<extra></extra>",
                ))
            fig_sf.update_layout(
                barmode="stack",
                height=max(350, len(sf_pct) * 38),
                xaxis={"title": "Anteil (%)", "range": [0, 100]},
                yaxis={"title": "", "autorange": "reversed"},
                legend={"orientation": "h", "y": -0.18, "x": 0},
            )
            st.plotly_chart(fig_sf, use_container_width=True)

        with ktab2:
            st.subheader("Sendungen als Karte (Format → Sender → Titel)")
            st.caption("Kachelgröße = Ausstrahlungen. Nachrichten-Formate sind eingeschlossen.")
            top_n_tm = st.slider("Max. Titel pro Sender", 10, 80, 30, key="sk_topn")
            # Top-Titel pro Sender begrenzen
            df_top = (
                df_sk.sort_values("ausstrahlungen", ascending=False)
                .groupby("sender").head(top_n_tm)
            )
            if df_top.empty:
                st.info("Keine Daten.")
            else:
                fig_tree = px.treemap(
                    df_top,
                    path=["format", "sender", "titel"],
                    values="ausstrahlungen",
                    color="format",
                    color_discrete_map={f: FORMAT_FARBEN_SK.get(f, "#BDBDBD")
                                        for f in df_top["format"].unique()},
                    hover_data={"ausstrahlungen": True, "genre": True},
                    title=f"Sendungslandschaft ({zeitraum_label_sk})",
                )
                fig_tree.update_traces(
                    texttemplate="<b>%{label}</b><br>%{value}×",
                    textfont_size=10,
                )
                fig_tree.update_layout(
                    height=700,
                    margin={"t": 40, "l": 10, "r": 10, "b": 10},
                )
                st.plotly_chart(fig_tree, use_container_width=True)

        with ktab3:
            st.subheader("Vollständiger Katalog")
            sort_by = st.selectbox(
                "Sortieren nach",
                ["Ausstrahlungen ↓", "Titel A–Z", "Sendetage ↓", "Gesamtminuten ↓"],
                key="sk_sort",
            )
            sort_map = {
                "Ausstrahlungen ↓": ("ausstrahlungen", False),
                "Titel A–Z":        ("titel", True),
                "Sendetage ↓":      ("tage_count", False),
                "Gesamtminuten ↓":  ("dauer_sum", False),
            }
            sort_col, sort_asc = sort_map[sort_by]

            df_tbl = (
                df_sk[["sender", "titel", "genre", "format",
                        "ausstrahlungen", "tage_count",
                        "erst_datum", "letzt_datum", "dauer_sum"]]
                .sort_values(sort_col, ascending=sort_asc)
            )
            st.dataframe(
                df_tbl.rename(columns={
                    "sender": "Sender", "titel": "Titel", "genre": "Genre",
                    "format": "Format", "ausstrahlungen": "Ausstr.",
                    "tage_count": "Sendetage", "erst_datum": "Erstes",
                    "letzt_datum": "Letztes", "dauer_sum": "Ges.-Min.",
                }),
                hide_index=True, use_container_width=True,
                column_config={
                    "Ausstr.": st.column_config.NumberColumn(format="%d ×"),
                    "Ges.-Min.": st.column_config.NumberColumn(
                        "Gesamt (min)", format="%d min"
                    ),
                },
                height=600,
            )
