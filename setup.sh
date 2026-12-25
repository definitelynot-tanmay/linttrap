#!/bin/bash
# Installs the linter versions listed in versions.json, inside this folder. Needs Python 3.10+, Node 20+ and Rust (Eugene is built from source).
set -e; cd "$(dirname "$0")"
v() { python3 -c 'import json, sys; print(json.load(open("versions.json"))[sys.argv[1]])' "$1"; }
python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt "squawk-cli==$(v Squawk)"
mkdir -p tools && npm install --prefix tools --ignore-scripts --no-audit --no-fund "@flvmnt/pgfence@$(v pgfence)" "migrationpilot@$(v MigrationPilot)"
[ "$(tools/cargo/bin/eugene --version 2>/dev/null)" = "eugene $(v Eugene)" ] || cargo install eugene --version "$(v Eugene)" --locked --force --root tools/cargo
