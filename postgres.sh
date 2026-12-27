#!/bin/bash
# Prints the folder with the programs of one Postgres version, e.g. "bash postgres.sh 18". If it isn't installed, downloads it from conda-forge into tools/ (Linux x64).
set -e; cd "$(dirname "$0")"; V=$1
[[ $V =~ ^1[5-9]$ ]] || { echo "Postgres $V isn't supported here: use 15, 16, 17, 18 or 19." >&2; exit 2; }
for d in "/usr/lib/postgresql/$V/bin" "$PWD/tools/postgres/$V/bin"; do if [ -x "$d/initdb" ]; then echo "$d"; exit 0; fi; done
[ "$(uname -sm)" = "Linux x86_64" ] || { echo "Install PostgreSQL $V and set PGBIN to its bin folder." >&2; exit 2; }
echo "Downloading PostgreSQL $V ..." >&2; mkdir -p tools/postgres; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
curl -fsSL --retry 3 -o "$T/m.tar.bz2" https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.10.0-1.tar.bz2
echo "ac4e93e4e20c41525042e7c789efc6a3a615a954dfed52afebe83ddafe4199ad  $T/m.tar.bz2" | sha256sum -c --quiet - >&2
tar -xjf "$T/m.tar.bz2" -C "$T" bin/micromamba
"$T/bin/micromamba" create -y -q --no-rc -r "$T/root" -p "$PWD/tools/postgres/$V" -c conda-forge --override-channels "postgresql=$V" >&2
echo "$PWD/tools/postgres/$V/bin"
