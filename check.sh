#!/bin/bash
# Checks your own migration on a throwaway Postgres. Never connects to your databases.   bash check.sh --help
set -e; export CALLER=$PWD; cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt; }
if [ $# = 0 ] || [ "$1" = -h ] || [ "$1" = --help ]; then exec .venv/bin/python check.py --help; fi
args=(); while [ $# -gt 0 ]; do case $1 in --pg) PG=$2; shift 2 || { echo "check.sh: --pg needs a version, e.g. --pg 18"; exit 2; } ;; --pg=*) PG=${1#--pg=}; shift ;; *) args+=("$1"); shift ;; esac; done
if [ -n "$PG" ]; then unset PGBIN; export PG; fi
exec bash run.sh check.py "${args[@]}"
