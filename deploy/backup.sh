#!/usr/bin/env bash
# Runs in the backup service.
#   backup.sh        dump every night at 03:00 UTC, and at start if the last dump is old
#   backup.sh once   dump now and exit
set -euo pipefail

dir=${BACKUP_DIR:-/backups}
keep=${BACKUP_KEEP_DAYS:-14}
export MYSQL_PWD=$DB_PASSWORD
# Dumps hold password hashes.
umask 077

backup() {
  local name partial
  name="$DB_NAME-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
  partial="$dir/.$name.partial"
  # Errors are checked by hand: `set -e` is off inside a function used in a condition.
  if mysqldump -h "$DB_HOST" -u "$DB_USER" \
      --single-transaction --quick --routines --triggers --no-tablespaces \
      --set-gtid-purged=OFF "$DB_NAME" | gzip > "$partial" \
    && gzip -t "$partial" \
    && mv "$partial" "$dir/$name"; then
    echo "backup written: $name"
  else
    rm -f "$partial"
    echo "backup FAILED; older dumps kept" >&2
    return 1
  fi
  # Only reached after a good dump, so a broken database never ages out the last copies.
  if (( keep > 0 )); then
    find "$dir" -maxdepth 1 -name "$DB_NAME-*.sql.gz" -mtime "+$((keep - 1))" -print -delete
  fi
}

case ${1:-loop} in
  once)
    backup
    ;;
  loop)
    # So that `docker stop` does not have to wait for the sleep.
    trap 'exit 0' TERM INT
    rm -f "$dir"/.*.partial
    # Not `find | grep -q`: under pipefail, find killed by SIGPIPE would read as "no dump".
    if [[ -z $(find "$dir" -name "$DB_NAME-*.sql.gz" -mmin -1440 -print -quit) ]]; then
      backup || true
    fi
    while true; do
      now=$(date -u +%s)
      next=$(date -u -d "today 03:00" +%s)
      (( next > now )) || next=$((next + 86400))
      sleep $((next - now)) & wait $!
      # A failure is retried hourly rather than waiting a whole day.
      until backup; do sleep 3600 & wait $!; done
    done
    ;;
  *)
    echo "usage: backup.sh [once]" >&2
    exit 2
    ;;
esac
