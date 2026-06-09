# ÖRR Programm-Analyse

Analysiert ARD, ZDF und weitere öffentlich-rechtliche Sender auf politische Ausgewogenheit, Zielgruppen-Balance und Inhalts-Wiederholungen.

## Schnellstart

```bash
docker compose up -d --build
```

Die App ist danach unter `http://localhost` erreichbar.

---

## Architektur

```
webapp.py          Streamlit-Frontend (read-only, keine Admin-Funktionen)
fetch.py           CLI-Tool für alle Daten-Updates (Admin)
daten_laden.py     Datenquellen: ARD-Scraping, Tagesschau-API, XMLTV
db.py              SQLite-Datenbankschicht
updater.py         Einfacher Wrapper für den Docker-Scheduler
```

### Infrastruktur (docker-compose.yml)

| Service | Funktion |
|---|---|
| `webapp` | Streamlit auf Port 8501 (intern) |
| `scheduler` | Tägliches Daten-Update (06:00 Tagesschau + ARD, 08:00 XMLTV) |
| `nginx` | Reverse Proxy auf Port 80 |
| `certbot` | SSL-Zertifikat-Erneuerung (nur Produktion) |

Persistenz: SQLite-Datenbank unter `output/oerr.db` (Docker-Volume `oerr_data`).

---

## Datenquellen

### 1. TvProfil (XMLTV online)

Primärquelle für Programmdaten. Liefert EPG für 19 Sender direkt über HTTP.

```bash
python fetch.py xmltv          # alle Sender laden
python fetch.py xmltv --tage 14
```

Enthaltene Sender: Das Erste, ZDF, ZDF Neo, ZDF Info, ONE, tagesschau24, ARD alpha, Phoenix, 3sat, arte, KiKA, MDR, NDR, WDR, SWR, BR.

### 2. Lokale XMLTV-Datei

Für vollständigere Daten (alle Regionalprogramme) kann eine EPG-Datei von [xmltv.info](https://xmltv.info/) heruntergeladen und importiert werden.

```bash
python fetch.py xmltv --pfad /pfad/zur/epg.xml
python fetch.py xmltv --url https://example.com/epg.xml
```

### 3. ARD-Programm (Scraping)

Scrapt programm.ard.de für die 9 ARD-Kanäle. Langsamer als XMLTV, aber unabhängig von Drittquellen. Liefert keine Wiederholungs-Flags.

```bash
python fetch.py ard --tage 7
```

### 4. Tagesschau-API

Lädt aktuelle Nachrichtenartikel von `tagesschau.de/api2u/news/` für die Themen-/Agenda-Analyse.

```bash
python fetch.py ts --tage 14
```

---

## Daten aktualisieren (CLI)

Alle administrativen Aufgaben laufen über `fetch.py`. Die Web-Oberfläche ist read-only.

```bash
# Im laufenden Container:
docker compose exec webapp python fetch.py alle
docker compose exec webapp python fetch.py xmltv
docker compose exec webapp python fetch.py ts --tage 14
docker compose exec webapp python fetch.py stats

# Lokal (Python 3.12+, Abhängigkeiten installiert):
python fetch.py alle --dry-run    # zeigen ohne zu schreiben
python fetch.py stats
```

### Automatischer Zeitplan (Docker-Scheduler)

| Zeit | Job |
|---|---|
| Montag 05:00 | XMLTV von `XMLTV_URL` herunterladen & importieren |
| Täglich 06:00 | Tagesschau-Artikel + ARD-Scraping |

Standard-Quelle ist `https://xmltv.info/de/epg.xml` (kein Account nötig). Überschreiben via Umgebungsvariable `XMLTV_URL` im `scheduler`-Service oder per Flag:

```bash
docker compose exec webapp python fetch.py xmltv
docker compose exec webapp python fetch.py xmltv --url https://andere-quelle/epg.xml
docker compose exec webapp python fetch.py xmltv --pfad /app/output/epg.xml
```

---

## Analyse-Module

### Politische Ausgewogenheit

Sucht in Titeln, Untertiteln und Beschreibungen nach Schlüsselwörtern (Politikernamen) pro Partei. Zeigt Erwähnungshäufigkeit aufgeteilt nach Sender und Zeitraum.

**Einschränkung:** Keyword-basiert, kein semantisches Verständnis. Eine Erwähnung von "Merz" zählt unabhängig davon, ob der Kontext positiv oder kritisch ist.

### Themenverteilung

Ordnet Sendungen definierten Themen zu (Klima, Migration, Wirtschaft, …) und zeigt deren Anteil am Gesamtprogramm.

### Dauerschleifen & Wiederholungen

Zählt, wie oft dieselbe Sendung im Analysezeitraum ausgestrahlt wird. Nachrichten-Formate (Tagesschau, heute, Sportschau, …) werden bewusst ausgeblendet, da tägliche Wiederholung deren Kernaufgabe ist.

**Hinweis zu tagesschau24:** Der Kanal füllt Nacht- und Wochenendstunden regulär mit Entertainment-Wiederholungen aus Das Erste — darunter Quiz-Sendungen wie *Gefragt Gejagt*. Wenn solche Sendungen in der Dauerschleifen-Analyse unter "tagesschau24" auftauchen, sind die Daten korrekt. Es ist selbst ein Analysebefund: Ein 24h-Nachrichtenkanal füllt einen erheblichen Teil der Sendezeit mit Entertainment-Loops.

### Zielgruppen-Balance

Schätzt anhand von Genre und Titel-Keywords, welche Altersgruppe eine Sendung primär anspricht, und vergleicht das mit der Bevölkerungsverteilung.

### Tagesschau: Agenda-Analyse

Analysiert Tagesschau-Artikel nach Ressort und Thema über die Zeit.

---

## Deployment (Produktion)

### Voraussetzungen

- Linux-Server mit Docker
- Öffentlich erreichbare Domain
- Ports 80 und 443 offen

### Einrichten

```bash
git clone <repo> oerr_analyse
cd oerr_analyse

# nginx/nginx.conf: DEINE-DOMAIN.de durch echte Domain ersetzen

# SSL-Zertifikat erstellen (einmalig, Bootstrapping):
# 1. Nginx temporär ohne HTTPS starten:
#    → HTTPS-Block in nginx.conf auskommentieren
docker compose up -d nginx

# 2. Zertifikat holen:
docker compose run certbot certonly --webroot \
  --webroot-path=/var/www/certbot \
  -d ihre-domain.de --email ihre@email.de --agree-tos

# 3. HTTPS-Block wieder einkommentieren, Nginx neu starten:
docker compose restart nginx

# 4. App starten:
docker compose up -d
```

### Erstes Daten-Update

```bash
docker compose exec webapp python fetch.py alle
```

---

## Lokale Entwicklung

```bash
pip install -r requirements.txt
python fetch.py alle               # Daten laden
streamlit run webapp.py            # App starten → http://localhost:8501
```

Für XMLTV-Import ohne Docker wird standardmäßig `C:\Users\Bernd\Downloads\epg.xml` gesucht (konfigurierbar via `XMLTV_DEFAULT_PFAD` in `daten_laden.py`).

---

## Bekannte Einschränkungen

- **TvProfil-Verfügbarkeit:** Die Kanal-Keys für neuere Sender (ZDF Info, Regionalkanäle) sind nicht offiziell dokumentiert. Nicht-erreichbare Kanäle werden beim Fetch übersprungen und geloggt.
- **ARD-Scraping:** Abhängig von der HTML-Struktur von programm.ard.de. Bei Layout-Änderungen der Seite können Anpassungen der CSS-Selektoren nötig sein (siehe `_scrape_ard_tag()` in `daten_laden.py`).
- **XMLTV-Channel-IDs:** Verschiedene XMLTV-Quellen verwenden unterschiedliche Channel-IDs für dieselben Sender. Die Normalisierungstabelle (`OERR_CHANNEL_NAMEN` in `daten_laden.py`) muss ggf. erweitert werden.
