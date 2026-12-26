#!/usr/bin/env bash
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
OUT="${1:-results/demo_persistent}"
python3 -m rebeca_planner.simulation \
  --input examples/persistent_hazard.json \
  --out "$OUT"
printf '\nOpen the animation: %s/simulation.html\n' "$OUT"
if command -v xdg-open >/dev/null 2>&1; then
  echo 'Or open the HTML file using xdg-open (not opened automatically).'
fi
