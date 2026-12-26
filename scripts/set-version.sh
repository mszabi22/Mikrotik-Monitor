#!/usr/bin/env bash
# Egységes verziószám beállítása a VERSION fájlban. Használat: bash scripts/set-version.sh 1.2.3   (a vezető "v" elhagyható)
set -euo pipefail
v="${1:-}"
v="${v#v}"
if ! [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]]; then
  echo "Érvénytelen verzió: '${1:-}' (a formátum: 1.2.3, előtte opcionálisan v)" >&2
  exit 1
fi
cd "$(dirname "$0")/.."
echo "$v" > VERSION
echo "Verzió beállítva: $v (ne felejtsd el a CHANGELOG.md-t: új '## [$v]' bejegyzés)"
