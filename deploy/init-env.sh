#!/bin/sh
# Turns an example env file into a working one: every REPLACE_generate becomes a strong random value, every
# REPLACE_same_as_X becomes the value of X. What is left (REPLACE_your-domain…) is for you to fill.
#
#   sh deploy/init-env.sh .env.example .env
#   sh deploy/init-env.sh .env.production.example .env
#
# Needs openssl (present on every Linux server and in Git for Windows). Refuses to overwrite an existing file.
set -eu

SRC="${1:?usage: init-env.sh <example> <target>}"
DST="${2:?usage: init-env.sh <example> <target>}"
[ -f "$SRC" ] || { echo "No such file: $SRC"; exit 1; }
[ -e "$DST" ] && { echo "$DST already exists: not overwriting it (move it away first)."; exit 1; }

umask 077
TMP="$(mktemp)"
: > "$TMP"

value_for() {
  case "$1" in
    *FERNET*) openssl rand -base64 32 | tr '+/' '-_' ;;
    API_SECRET_KEY|SECRET_KEY) openssl rand -base64 48 | tr -d '\n/+=' | cut -c1-64 ;;
    *) openssl rand -base64 32 | tr -d '\n/+=' | cut -c1-32 ;;
  esac
}

# Pass 1: generate.
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    *=REPLACE_generate)
      key="${line%%=*}"
      printf '%s=%s\n' "$key" "$(value_for "$key")" >> "$TMP" ;;
    *) printf '%s\n' "$line" >> "$TMP" ;;
  esac
done < "$SRC"

# Pass 2: copy values (REPLACE_same_as_X).
OUT="$(mktemp)"
while IFS= read -r line || [ -n "$line" ]; do
  while :; do
    case "$line" in
      *REPLACE_same_as_*)
        ref="$(printf '%s' "$line" | sed -E 's/.*REPLACE_same_as_([A-Z0-9_]+).*/\1/')"
        val="$(grep -E "^${ref}=" "$TMP" | head -n1 | cut -d= -f2-)"
        [ -n "$val" ] || { echo "Cannot resolve REPLACE_same_as_${ref}"; rm -f "$TMP" "$OUT"; exit 1; }
        line="$(printf '%s' "$line" | sed "s|REPLACE_same_as_${ref}|${val}|")" ;;
      *) break ;;
    esac
  done
  printf '%s\n' "$line" >> "$OUT"
done < "$TMP"

mv "$OUT" "$DST"
rm -f "$TMP"
chmod 600 "$DST"
echo "Wrote $DST."
if grep -q '^[^#]*REPLACE_' "$DST"; then
  echo "Still to fill by hand:"
  grep -n '^[^#]*REPLACE_' "$DST" | sed 's/=.*/=.../'
fi
