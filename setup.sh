#!/bin/bash
# Installs the exact tool versions the scoreboard was made with, inside this folder. Needs Python 3.10+, Node 20+ and Rust (Eugene is built from source).
set -e; cd "$(dirname "$0")"
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
mkdir -p tools && npm install --prefix tools --ignore-scripts --no-audit --no-fund @flvmnt/pgfence@0.10.0 migrationpilot@1.6.4
[ -x tools/cargo/bin/eugene ] || cargo install eugene --version 0.8.5 --locked --root tools/cargo
