#!/bin/bash
# Installs the linter versions listed in versions.json, inside this folder. Needs Python 3.10+, Node 20+, Rust (for Eugene) and Go (for Bytebase).
set -e; cd "$(dirname "$0")"
v() { python3 -c 'import json, sys; print(json.load(open("versions.json"))[sys.argv[1]])' "$1"; }
python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt "squawk-cli==$(v Squawk)"
mkdir -p tools && npm install --prefix tools --ignore-scripts --no-audit --no-fund "@flvmnt/pgfence@$(v pgfence)" "migrationpilot@$(v MigrationPilot)"
[ "$(tools/cargo/bin/eugene --version 2>/dev/null)" = "eugene $(v Eugene)" ] || cargo install eugene --version "$(v Eugene)" --locked --force --root tools/cargo
# Bytebase's rules are a separate Go library. Every Bytebase release says which version of it it uses.
if [ "$(tools/bytebase/bytebase-lint --version 2>/dev/null)" != "bytebase $(v Bytebase)" ]; then
  rules=$(curl -fsSL --retry 3 "https://raw.githubusercontent.com/bytebase/bytebase/$(v Bytebase)/go.mod" | grep -oE 'github.com/bytebase/omni v[^ ]+' | tr ' ' '@')
  rm -rf tools/bytebase; mkdir -p tools/bytebase; cp bytebase/main.go tools/bytebase/; cd tools/bytebase
  export GOTOOLCHAIN=auto; go mod init bytebase-lint 2>/dev/null; go get "$rules"; go mod tidy; go build -trimpath -ldflags "-X main.version=$(cd ../..; v Bytebase)" -o bytebase-lint .
fi
