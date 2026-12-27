#!/bin/bash
# Installs the linter versions listed in versions.json, inside this folder. Needs Python 3.10+, Node 20+, Rust, Go (for Bytebase), and Linux on x86-64 (for pg-migration-lint).
set -e; cd "$(dirname "$0")"
v() { python3 -c 'import json, sys; print(json.load(open("versions.json"))[sys.argv[1]])' "$1"; }
python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt "squawk-cli==$(v Squawk)"
mkdir -p tools && npm install --prefix tools --ignore-scripts --no-audit --no-fund "@flvmnt/pgfence@$(v pgfence)" "migrationpilot@$(v MigrationPilot)"
crates=()
for t in Eugene:eugene safe-migrate:safe-migrate diesel-guard:diesel-guard pgsafe:pgsafe; do
  c=${t#*:}; n=$(v "${t%:*}"); [ "$("tools/cargo/bin/$c" --version 2>/dev/null)" = "$c $n" ] || crates+=("$c@$n")
done
[ ${#crates[@]} = 0 ] || cargo install "${crates[@]}" --locked --force --root tools/cargo
# From its GitHub releases: the pg-migration-lint on PyPI is another project.
if [ "$(tools/pg-migration-lint/pg-migration-lint --version 2>/dev/null)" != "pg-migration-lint $(v pg-migration-lint)" ]; then
  f="pg-migration-lint-$(v pg-migration-lint)-x86_64-unknown-linux-musl.tar.gz"; u="https://github.com/robert-sjoblom/pg-migration-lint/releases/download/v$(v pg-migration-lint)"
  rm -rf tools/pg-migration-lint; mkdir -p tools/pg-migration-lint
  (cd tools/pg-migration-lint && curl -fsSL --retry 3 -O "$u/$f" -O "$u/$f.sha256" && sha256sum -c --quiet "$f.sha256" && tar xzf "$f" && rm "$f" "$f.sha256")
fi
# Bytebase's rules are a separate Go library. Every Bytebase release says which version of it it uses.
if [ "$(tools/bytebase/bytebase-lint --version 2>/dev/null)" != "bytebase $(v Bytebase)" ]; then
  rules=$(curl -fsSL --retry 3 "https://raw.githubusercontent.com/bytebase/bytebase/$(v Bytebase)/go.mod" | grep -oE 'github.com/bytebase/omni v[^ ]+' | tr ' ' '@')
  rm -rf tools/bytebase; mkdir -p tools/bytebase; cp bytebase/main.go tools/bytebase/; cd tools/bytebase
  export GOTOOLCHAIN=auto; go mod init bytebase-lint 2>/dev/null; go get "$rules"; go mod tidy; go build -trimpath -ldflags "-X main.version=$(cd ../..; v Bytebase)" -o bytebase-lint .
fi
