#!/bin/bash
# Checks your own migration on a throwaway Postgres. Never connects to your databases.   bash check.sh --help
set -e; export CALLER=$PWD; cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt; }
if [ $# = 0 ] || [ "$1" = -h ] || [ "$1" = --help ]; then exec .venv/bin/python check.py --help; fi
exec bash run.sh check.py "$@"
