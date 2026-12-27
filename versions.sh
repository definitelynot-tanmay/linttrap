#!/bin/bash
# Runs versions.py on every Postgres version at once and writes newer.json. Downloads the versions that aren't installed.   bash versions.sh [--time]
set -e; cd "$(dirname "$0")"; D=$(mktemp -d); trap 'rm -rf "$D"' EXIT; pids=()
for v in 15 16 17 18 19; do bash postgres.sh $v >/dev/null; done; unset PGBIN
for v in 15 16 17 18 19; do PG=$v PORT=$((54400 + v)) bash run.sh versions.py --seed 1 --contexts 32 --out "$D/$v.json" "$@" & pids+=($!); done
for p in "${pids[@]}"; do wait "$p"; done
.venv/bin/python versions.py --merge "$D"
