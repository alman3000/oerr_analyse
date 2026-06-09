#!/bin/bash
# ============================================================
# ÖRR Analyse – Deployment auf Debian VPS
# Einmalig ausführen: bash deploy.sh
# Voraussetzung: SSH-Zugang als root oder sudo-User
# ============================================================

set -e

DOMAIN="${1:-DEINE-DOMAIN.de}"
EMAIL="${2:-deine@email.de}"
REPO_DIR="/opt/oerr-analyse"

echo "=== ÖRR Analyse Deployment ==="
echo "Domain: $DOMAIN"
echo "Verzeichnis: $REPO_DIR"
echo ""

# ── 1. System-Pakete ────────────────────────────────────────
apt-get update -qq
apt-get install -y --no-install-recommends \
    docker.io \
    docker-compose-plugin \
    git \
    curl

systemctl enable --now docker

# ── 2. Projektdateien hochladen ──────────────────────────────
# (Manuell: scp -r oerr_analyse/ user@vps:/opt/oerr-analyse/)
# Oder via git clone wenn in einem Repo:
# git clone https://github.com/... $REPO_DIR

mkdir -p "$REPO_DIR/output"
mkdir -p "$REPO_DIR/nginx/ssl"

# ── 3. Domain in nginx.conf einsetzen ───────────────────────
sed -i "s/DEINE-DOMAIN.de/$DOMAIN/g" "$REPO_DIR/nginx/nginx.conf"

# ── 4. Zunächst ohne SSL starten (für Certbot) ──────────────
# nginx.conf temporär auf HTTP-only schalten
cat > "$REPO_DIR/nginx/nginx.conf.http" << 'NGINX_HTTP'
worker_processes auto;
events { worker_connections 1024; }
http {
    server_tokens off;
    server {
        listen 80;
        server_name _;
        location /.well-known/acme-challenge/ {
            root /var/www/certbot;
        }
        location / {
            proxy_pass http://webapp:8501;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_set_header Host $host;
        }
    }
}
NGINX_HTTP

cp "$REPO_DIR/nginx/nginx.conf" "$REPO_DIR/nginx/nginx.conf.https"
cp "$REPO_DIR/nginx/nginx.conf.http" "$REPO_DIR/nginx/nginx.conf"

cd "$REPO_DIR"
docker compose up -d webapp nginx

# ── 5. SSL-Zertifikat holen ──────────────────────────────────
echo "Warte 10 Sekunden auf nginx..."
sleep 10

docker compose run --rm certbot certonly \
    --webroot \
    --webroot-path=/var/www/certbot \
    -d "$DOMAIN" \
    --email "$EMAIL" \
    --agree-tos \
    --no-eff-email

# nginx.conf auf HTTPS umschalten
cp "$REPO_DIR/nginx/nginx.conf.https" "$REPO_DIR/nginx/nginx.conf"

# ── 6. Alle Dienste starten ──────────────────────────────────
docker compose up -d

# ── 7. Initiales Daten-Update ────────────────────────────────
echo "Starte initiales Daten-Update..."
docker compose exec scheduler python updater.py --nur ts

echo ""
echo "============================================"
echo "Deployment abgeschlossen!"
echo "App erreichbar unter: https://$DOMAIN"
echo ""
echo "Nächste Schritte:"
echo "  1. XMLTV-Datei in $REPO_DIR/output/epg.xml ablegen"
echo "     -> docker compose exec scheduler python updater.py --nur xmltv"
echo ""
echo "  2. Status prüfen:"
echo "     docker compose ps"
echo "     docker compose logs webapp"
echo "============================================"
