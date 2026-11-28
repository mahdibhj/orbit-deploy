#!/bin/sh
# Production deploy / update of Orbit itself. Run from the repository root on the server:  sh deploy/deploy.sh
#
# It always names docker-compose.prod.yml, which makes Compose ignore docker-compose.override.yml (the local overlay),
# and refuses a .env that is not a production one.
set -eu

cd "$(dirname "$0")/.."
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"

[ -f .env ] || { echo "No .env here. Run: sh deploy/init-env.sh .env.production.example .env"; exit 1; }
grep -q '^DJANGO_SETTINGS_MODULE=config.settings.production' .env || { echo ".env is not a production file (DJANGO_SETTINGS_MODULE)."; exit 1; }
if grep -q '^[^#]*REPLACE_' .env; then echo ".env still contains REPLACE_ placeholders:"; grep -n '^[^#]*REPLACE_' .env | sed 's/=.*/=.../'; exit 1; fi
grep -q '^PUBLIC_URL=https://' .env || { echo "PUBLIC_URL must be https:// (Git providers send secrets to it)."; exit 1; }

mkdir -p volumes/postgres_data volumes/redis volumes/letsencrypt
chmod 600 .env
touch volumes/letsencrypt/acme.json && chmod 600 volumes/letsencrypt/acme.json

if $COMPOSE ps --status running postgres 2>/dev/null | grep -q postgres; then
  echo "Taking a backup before the update..."
  sh deploy/backup.sh || { echo "Backup failed: not deploying."; exit 1; }
fi

$COMPOSE build
$COMPOSE up -d --remove-orphans
$COMPOSE ps
echo "Done. Check: curl -fsS https://$(grep '^ORBIT_DOMAIN=' .env | cut -d= -f2)/login -o /dev/null && echo up"
