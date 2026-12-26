#!/usr/bin/env bash
# Create .env with random database passwords. Never overwrites an existing one.
#   ./deploy/init-env.sh                      try it on http://localhost
#   ./deploy/init-env.sh games.example.com    a real server, with HTTPS
set -euo pipefail
cd "$(dirname "$0")/.."

domain=${1:-}
if [[ -n $domain && ! $domain =~ ^[A-Za-z0-9.-]+$ ]]; then
  echo "Give a bare domain name, such as games.example.com" >&2
  exit 1
fi
if [[ -e .env ]]; then
  echo ".env already exists; not touching it." >&2
  exit 1
fi

password() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

settings=(
  -e "s|^DB_PASSWORD=.*|DB_PASSWORD=$(password)|"
  -e "s|^DB_ROOT_PASSWORD=.*|DB_ROOT_PASSWORD=$(password)|"
)
if [[ -n $domain ]]; then
  settings+=(-e "s|^SITE_ADDRESS=.*|SITE_ADDRESS=$domain|" -e "s|^PUBLIC_ORIGIN=.*|PUBLIC_ORIGIN=https://$domain|")
else
  settings+=(-e "s|^COOKIE_SECURE=.*|COOKIE_SECURE=false|" -e "s|^ALLOW_INSECURE_HTTP=.*|ALLOW_INSECURE_HTTP=true|")
fi

umask 077
# Write elsewhere first so a failure does not leave a half-made .env behind.
sed "${settings[@]}" .env.example > .env.tmp
mv .env.tmp .env
echo "Wrote .env. Start with: docker compose up -d --build"
