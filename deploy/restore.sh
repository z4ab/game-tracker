#!/usr/bin/env bash
# Replace the database with a dump from ./backups. Run on the server:
#   ./deploy/restore.sh                     list the dumps
#   ./deploy/restore.sh <file> [--yes]      restore one
# The site is down while it runs, and everyone has to log in again afterwards.
# A dump of the current data is taken first;
# SKIP_SAFETY_BACKUP=1 skips that when the database is too broken to dump.
set -euo pipefail
cd "$(dirname "$0")/.."
# Git Bash on Windows would rewrite the container paths below.
export MSYS_NO_PATHCONV=1

if [[ $# -eq 0 ]]; then
  ls -1t backups/*.sql.gz 2>/dev/null || echo "No dumps in ./backups" >&2
  exit 0
fi

file=$(basename "$1")
if [[ ! $file =~ ^[A-Za-z0-9_.-]+\.sql\.gz$ ]]; then
  echo "Not a dump file name: $file" >&2
  exit 1
fi

# Everything runs in throwaway backup containers, which can see ./backups even
# when its files belong to root.
# /dev/null: compose would otherwise swallow the answer to the question below.
in_backup() { docker compose run --rm --no-deps -T --entrypoint bash "$@" </dev/null; }

docker compose up -d --wait db
# Check the dump before touching anything.
in_backup backup -c "gzip -t /backups/$file && zcat /backups/$file | tail -n 1 | grep -q 'Dump completed'" \
  || { echo "backups/$file is missing or incomplete; nothing changed." >&2; exit 1; }

if [[ ${2:-} != --yes ]]; then
  read -rp "This replaces ALL current data with backups/$file. Type 'restore' to go on: " answer || answer=
  [[ $answer == restore ]] || { echo "Cancelled; nothing changed." >&2; exit 1; }
fi

docker compose stop api maintenance backup

if [[ ${SKIP_SAFETY_BACKUP:-} != 1 ]]; then
  # KEEP_DAYS=0 deletes nothing, so the dump being restored cannot be pruned.
  docker compose run --rm --no-deps -T -e BACKUP_KEEP_DAYS=0 backup once </dev/null
fi

# Dropping first removes tables added after the dump was taken.
if ! in_backup backup -c '
  set -euo pipefail
  export MYSQL_PWD=$DB_PASSWORD
  mysql -h "$DB_HOST" -u "$DB_USER" -e "DROP DATABASE IF EXISTS \`$DB_NAME\`; CREATE DATABASE \`$DB_NAME\`"
  zcat "/backups/$1" | mysql -h "$DB_HOST" -u "$DB_USER" "$DB_NAME"
  # Sessions ended since the dump (logout, password change) must not come back.
  mysql -h "$DB_HOST" -u "$DB_USER" "$DB_NAME" -e "DELETE FROM user_session"
' restore "$file"; then
  echo "Restore FAILED and the site is left stopped. Fix the cause and run this again." >&2
  exit 1
fi

# `up` runs setup again, which applies any migrations newer than the dump.
echo "Restored backups/$file. Everyone has to log in again. Starting the site."
docker compose up -d
