#!/bin/bash
# Starts a throwaway Postgres 16, runs one script against it, removes the server again.   bash run.sh [script.py] [flags]
set -e; PORT=${PORT:-54329}; cd "$(dirname "$0")"; B=${PGBIN:-/usr/lib/postgresql/16/bin}; P=$(mktemp -d /tmp/linttrap.XXXX)
AS=(); if [ "$(id -u)" = 0 ]; then AS=(runuser -u postgres --); chown postgres "$P"; fi   # Postgres refuses to run as root
trap '"${AS[@]}" $B/pg_ctl -D $P/data -m fast stop >/dev/null; rm -rf "$P"' EXIT
"${AS[@]}" $B/initdb -D $P/data -U postgres -A trust -E UTF8 --no-locale >/dev/null
"${AS[@]}" $B/pg_ctl -D $P/data -o "-p $PORT -k $P -c listen_addresses=127.0.0.1 -c fsync=off -c autovacuum=off" -l $P/log -w start >/dev/null
S=${1:-fuzz.py}; [ $# -gt 0 ] && shift; .venv/bin/python "$S" "$P" "$PORT" "$@"
