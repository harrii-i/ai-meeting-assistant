#!/usr/bin/env bash
# Runs a project-local PostgreSQL cluster for development WITHOUT Docker.
# Data lives in .devdata/postgres (git-ignored). Listens on localhost:5433 so it
# never collides with a system PostgreSQL on 5432.
#
# Usage: infrastructure/scripts/dev-postgres.sh {start|stop|status|reset}
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PGDATA="$ROOT/.devdata/postgres"
PORT="${DEV_PG_PORT:-5433}"
LOG="$ROOT/.devdata/postgres.log"

ensure_cluster() {
  if [ ! -f "$PGDATA/PG_VERSION" ]; then
    mkdir -p "$PGDATA"
    initdb -D "$PGDATA" -U postgres --auth=trust --encoding=UTF8 >/dev/null
    echo "listen_addresses = 'localhost'" >> "$PGDATA/postgresql.conf"
    echo "port = $PORT" >> "$PGDATA/postgresql.conf"
    echo "unix_socket_directories = '$PGDATA'" >> "$PGDATA/postgresql.conf"
  fi
}

create_dbs() {
  for db in meeting_assistant meeting_assistant_test; do
    psql -h localhost -p "$PORT" -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 \
      || createdb -h localhost -p "$PORT" -U postgres "$db"
  done
}

case "${1:-start}" in
  start)
    ensure_cluster
    if pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then echo "already running on :$PORT"; else
      pg_ctl -D "$PGDATA" -l "$LOG" -w start >/dev/null && echo "started on :$PORT"; fi
    create_dbs ;;
  stop)   pg_ctl -D "$PGDATA" -w stop ;;
  status) pg_ctl -D "$PGDATA" status ;;
  reset)  pg_ctl -D "$PGDATA" -w stop 2>/dev/null || true; rm -rf "$PGDATA"; "$0" start ;;
  *) echo "usage: $0 {start|stop|status|reset}"; exit 1 ;;
esac
