#!/usr/bin/env bash
# Giro completo dei bench contro il pod acceso, in ordine di quanto costano.
#
# tools per primo di proposito: se il parser dei tool call non funziona, il pod e'
# configurato male e non ha senso spendere altri venti minuti a misurarlo.
# ramp per ultimo: e' il piu' lungo e il meno fragile.
#
#   ./run.sh              # tutto
#   ./run.sh decode ramp  # solo alcuni

set -uo pipefail
QUI="$(cd "$(dirname "$0")" && pwd)"
eval "$("$QUI/pod.sh" url)"
export VLLM_URL

BENCH=("$@")
[ ${#BENCH[@]} -eq 0 ] && BENCH=(tools decode prefill quality longctx ramp)

for b in "${BENCH[@]}"; do
  echo ""
  echo "=============================================================="
  echo "  $b   $(date '+%H:%M:%S')"
  echo "=============================================================="
  ( cd "$QUI/bench" && uv run "$b.py" ) || echo ">> $b fallito, proseguo"
done

echo ""
echo "Fatto. Ricordati: ./pod.sh spegni"
