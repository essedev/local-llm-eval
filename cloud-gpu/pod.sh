#!/usr/bin/env bash
# Ciclo di vita del pod RunPod su cui gira Qwen3.8-27B servito da vLLM.
#
# Perche' esiste: throughput/ misura questo stesso modello su M5 32 GB a 8,0 tok/s
# in decode. Qui si misura lo stesso modello su una GPU vera, con lo stesso prompt
# e le stesse metriche, per sapere quanto costa e quanto rende affittarla a ore.
#
# RunPod e' un banco di prova, non un fornitore: serve una GPU nvidia a ore, non
# una piattaforma. I numeri valgono per la scheda, non per RunPod.
#
#   ./pod.sh crea [variante]   crea il pod (default: nvfp4)
#   ./pod.sh attendi           attende che vLLM risponda su /v1/models
#   ./pod.sh stato             stato, costo maturato, saldo residuo
#   ./pod.sh url               esporta VLLM_URL per i bench
#   ./pod.sh log               dove leggere i log, e cosa si vede da fuori
#   ./pod.sh spegni            TERMINA il pod. Sempre, a fine sessione.
#
# Varianti (una per cella dell'esperimento, mai due configurazioni sullo stesso pod):
#   nvfp4       NVFP4 su Blackwell, kernel nativi. La configurazione di riferimento.
#   nvfp4-mtp   idem + testa MTP in speculative decoding (3 token di draft).
#   fp8         FP8 ufficiale Qwen, 28 GB di pesi: richiede una scheda da 48 GB.

set -euo pipefail
QUI="$(cd "$(dirname "$0")" && pwd)"
set -a; . "$QUI/.env.local"; set +a
: "${RUNPOD_API_KEY:?manca RUNPOD_API_KEY in cloud-gpu/.env.local}"

API="https://rest.runpod.io/v1"
H=(-H "Authorization: Bearer $RUNPOD_API_KEY" -H "Content-Type: application/json")

# Sovrascrivibili da ambiente senza toccare lo script.
GPU="${GPU:-NVIDIA GeForce RTX 5090}"
CLOUD="${CLOUD:-COMMUNITY}"      # SECURE costa il 40% in piu' a parita' di scheda
DISCO_GB="${DISCO_GB:-60}"       # i pesi NVFP4 pesano ~15 GB, FP8 ~28 GB
CTX="${CTX:-262144}"             # contesto nativo del modello
IMG="${IMG:-vllm/vllm-openai:latest}"

# ---------------------------------------------------------------- le varianti

# Flag comuni a tutte le varianti.
#   --reasoning-parser qwen3    separa il ragionamento dal contenuto: senza,
#                               il thinking finisce dentro content e falsa i token/s
#   --tool-call-parser qwen3_coder + --enable-auto-tool-choice
#                               obbligatori per il tool calling. Col parser sbagliato
#                               vLLM restituisce tool_calls: null e content pieno di
#                               markup: nessun errore HTTP, applicazione muta.
comuni() {
  cat <<EOF
"--tensor-parallel-size","1",
"--max-model-len","$CTX",
"--kv-cache-dtype","fp8",
"--reasoning-parser","qwen3",
"--enable-auto-tool-choice",
"--tool-call-parser","qwen3_coder",
"--host","0.0.0.0","--port","8000"
EOF
}

start_cmd() {
  case "$1" in
  nvfp4)
    echo "[\"--model\",\"Inferact/Qwen3.8-27B-NVFP4\",$(comuni)]" ;;
  nvfp4-mtp)
    echo "[\"--model\",\"Inferact/Qwen3.8-27B-NVFP4\",\"--speculative-config\",\
\"{\\\"method\\\":\\\"mtp\\\",\\\"num_speculative_tokens\\\":3}\",$(comuni)]" ;;
  fp8)
    echo "[\"--model\",\"Qwen/Qwen3.8-27B-FP8\",$(comuni)]" ;;
  *)
    echo "variante sconosciuta: $1 (nvfp4 | nvfp4-mtp | fp8)" >&2; exit 1 ;;
  esac
}

salva_pod_id() {
  # POD_ID vive in .env.local accanto alla chiave: i bench lo leggono da li'.
  local id="$1"
  grep -v '^POD_ID=' "$QUI/.env.local" > "$QUI/.env.local.tmp" || true
  echo "POD_ID=$id" >> "$QUI/.env.local.tmp"
  mv "$QUI/.env.local.tmp" "$QUI/.env.local"
  chmod 600 "$QUI/.env.local"
}

esigi_pod() {
  : "${POD_ID:?nessun pod: lancia prima ./pod.sh crea}"
}

# ------------------------------------------------------------------- comandi

case "${1:-stato}" in

crea)
  VAR="${2:-nvfp4}"
  if [ -n "${POD_ID:-}" ]; then
    echo "C'e' gia' un POD_ID in .env.local ($POD_ID)." >&2
    echo "Un pod per cella: termina quello prima ('./pod.sh spegni')." >&2
    exit 1
  fi
  CMD="$(start_cmd "$VAR")"
  echo "GPU      : $GPU ($CLOUD)"
  echo "variante : $VAR"
  echo "contesto : $CTX"
  RISP=$(curl -s -X POST "${H[@]}" "$API/pods" -d "{
    \"name\": \"qwen38-27b-$VAR\",
    \"imageName\": \"$IMG\",
    \"cloudType\": \"$CLOUD\", \"computeType\": \"GPU\",
    \"gpuTypeIds\": [\"$GPU\"], \"gpuCount\": 1,
    \"containerDiskInGb\": $DISCO_GB, \"volumeInGb\": 0,
    \"ports\": [\"8000/http\"],
    \"dockerEntrypoint\": [\"python3\",\"-m\",\"vllm.entrypoints.openai.api_server\"],
    \"dockerStartCmd\": $CMD
  }")
  ID=$(echo "$RISP" | python3 -c "import sys,json;print(json.load(sys.stdin).get('id',''))" 2>/dev/null || true)
  if [ -z "$ID" ]; then
    echo "creazione fallita:" >&2; echo "$RISP" >&2; exit 1
  fi
  salva_pod_id "$ID"
  echo "pod      : $ID  (salvato in .env.local)"
  echo "Ora: ./pod.sh attendi"
  ;;

attendi)
  esigi_pod
  URL="https://$POD_ID-8000.proxy.runpod.net"
  echo "Attendo vLLM su $URL (immagine + pesi: 5-12 minuti al primo avvio)"
  for i in $(seq 1 90); do
    COD=$(curl -s -o /dev/null -w "%{http_code}" --max-time 20 "$URL/v1/models" || echo 000)
    if [ "$COD" = "200" ]; then
      echo ""; echo "pronto dopo ~$((i*20))s"
      curl -s "$URL/v1/models" | python3 -c "import sys,json;print('modello servito:',json.load(sys.stdin)['data'][0]['id'])"
      exit 0
    fi
    printf "\r  %3ds  HTTP %s" $((i*20)) "$COD"
    sleep 20
  done
  echo ""; echo "non pronto dopo 30 minuti: guarda './pod.sh log'" >&2; exit 1
  ;;

stato)
  esigi_pod
  curl -s "${H[@]}" "$API/pods/$POD_ID" | python3 -c "
import sys, json, datetime
d = json.load(sys.stdin)
print('id       ', d.get('id'))
print('stato    ', d.get('desiredStatus'))
print('gpu      ', d.get('gpuCount'), 'x', (d.get('machine') or {}).get('gpuTypeId'))
print('costo/h  ', d.get('costPerHr'), 'USD')
print('creato   ', d.get('createdAt'))
try:
    t0 = datetime.datetime.fromisoformat(d['createdAt'].replace('Z','+00:00'))
    ore = (datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds()/3600
    print('acceso da', round(ore,2), 'h  ->  maturati', round(ore*float(d.get('costPerHr') or 0),2), 'USD')
except Exception:
    pass
"
  echo "-- endpoint:"
  curl -s -o /dev/null -w "   HTTP %{http_code} su /v1/models\n" --max-time 25 \
    "https://$POD_ID-8000.proxy.runpod.net/v1/models" || true
  echo "-- saldo:"
  curl -s "${H[@]}" -X POST https://api.runpod.io/graphql \
    -d '{"query":"query { myself { clientBalance currentSpendPerHr } }"}' \
    | python3 -c "import sys,json;m=json.load(sys.stdin)['data']['myself'];print('   ',round(m['clientBalance'],2),'USD residui, spesa',m['currentSpendPerHr'],'USD/h')"
  ;;

url)
  esigi_pod
  echo "export VLLM_URL=https://$POD_ID-8000.proxy.runpod.net"
  ;;

log)
  esigi_pod
  # RunPod non espone i log dei pod: nessun endpoint REST, e l'introspection
  # GraphQL e' disabilitata sul loro Apollo. L'unico posto dove si leggono e' la
  # console. Qui si stampa dove guardare piu' cio' che si puo' sapere da fuori.
  echo "log del container: https://console.runpod.io/pods/$POD_ID"
  echo ""
  echo "Dall'esterno si vede solo questo:"
  COD=$(curl -s -o /dev/null -w "%{http_code}" --max-time 25 \
    "https://$POD_ID-8000.proxy.runpod.net/v1/models" || echo 000)
  echo "  HTTP $COD su /v1/models"
  case "$COD" in
    200) echo "  vLLM serve. Tutto a posto." ;;
    404) echo "  Il proxy risponde ma vLLM non ha ancora registrato le rotte:" \
              "sta scaricando i pesi o costruendo i CUDA graph. Normale fino a ~12 minuti." ;;
    502|503) echo "  Il container e' partito ma la porta 8000 non ascolta ancora." ;;
    000) echo "  Nessuna risposta dal proxy: il pod potrebbe non essere ancora acceso." ;;
    *) echo "  Codice inatteso: guarda la console." ;;
  esac
  echo ""
  echo "Se resta cosi' oltre i 15 minuti, il sospetto e' un OOM in fase di allocazione"
  echo "della KV cache: riprova con un contesto piu' corto, es. CTX=131072 ./pod.sh crea nvfp4"
  ;;

spegni)
  esigi_pod
  # 'stop' lascerebbe il container disk a erodere il credito. Con volumeInGb=0 non
  # c'e' nulla da conservare: si TERMINA.
  curl -s -X DELETE "${H[@]}" "$API/pods/$POD_ID" -w "\nHTTP %{http_code}\n"
  grep -v '^POD_ID=' "$QUI/.env.local" > "$QUI/.env.local.tmp" || true
  mv "$QUI/.env.local.tmp" "$QUI/.env.local"; chmod 600 "$QUI/.env.local"
  echo "Pod terminato, POD_ID rimosso. Verifica il saldo: $0 stato non funzionera' piu'."
  curl -s "${H[@]}" -X POST https://api.runpod.io/graphql \
    -d '{"query":"query { myself { clientBalance } }"}' \
    | python3 -c "import sys,json;print('saldo residuo:',round(json.load(sys.stdin)['data']['myself']['clientBalance'],2),'USD')"
  ;;

*) echo "uso: $0 {crea [nvfp4|nvfp4-mtp|fp8]|attendi|stato|url|log|spegni}"; exit 1 ;;
esac
