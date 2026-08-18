"""Costruisce il JSON di creazione del pod.

Sta in un file suo per una ragione: il dockerStartCmd e' uno script di shell dentro
una stringa JSON dentro un comando bash. Tre livelli di quoting che, scritti a mano,
si rompono in silenzio e producono un container che parte e muore senza dire perche'.

Uso: payload.py <variante> <gpu> <cloud> <disco_gb> <ctx> <immagine>
"""

import json
import shlex
import sys

VAR, GPU, CLOUD, DISCO, CTX, IMG = sys.argv[1:7]

MODELLI = {
    # Fra le quantizzazioni NVFP4 pubblicate, Inferact e' quella con l'accettazione
    # MTP piu' alta (0,897): e' l'accettazione a decidere quanto rende lo speculative.
    "nvfp4": ("Inferact/Qwen3.8-27B-NVFP4", []),
    "nvfp4-mtp": ("Inferact/Qwen3.8-27B-NVFP4",
                  ["--speculative-config", '{"method":"mtp","num_speculative_tokens":3}']),
    # 28 GB di pesi: sta solo su schede da 48 GB.
    "fp8": ("Qwen/Qwen3.8-27B-FP8", []),
}
if VAR not in MODELLI:
    sys.exit(f"variante sconosciuta: {VAR} ({' | '.join(MODELLI)})")
modello, extra = MODELLI[VAR]

argomenti = [
    "--model", modello, *extra,
    "--tensor-parallel-size", "1",
    "--max-model-len", CTX,
    "--kv-cache-dtype", "fp8",
    # Qwen3.8 e' un VLM e vLLM riserva una encoder cache da 16.384 token anche se
    # non le si mandera' mai un'immagine. Su una scheda da 32 GB quella riserva e'
    # la differenza fra partire e andare in OOM, e qui si misura solo testo.
    "--limit-mm-per-prompt", '{"image":0,"video":0}',
    # Il default 0,90 lascia inutilizzati 3,1 GiB dei 31,36 della scheda, e con
    # 24,18 GiB di pesi sono esattamente quelli che decidono quanto contesto entra:
    # a 0,90 vLLM stima un tetto di 70.560 token, a 0,96 lo raddoppia abbondantemente.
    "--gpu-memory-utilization", "0.96",
    # Il default e' 1024 sequenze concorrenti, con le strutture di scheduling
    # allocate a monte. La rampa arriva a 32: 64 e' gia' il doppio del necessario.
    "--max-num-seqs", "64",
    "--reasoning-parser", "qwen3",
    "--enable-auto-tool-choice",
    "--tool-call-parser", "qwen3_coder",
    "--host", "0.0.0.0", "--port", "8000",
]

vllm = " ".join(shlex.quote(a) for a in
                ["python3", "-m", "vllm.entrypoints.openai.api_server", *argomenti])

# RunPod non espone i log dei pod da API. Il container se li serve da solo su 8001,
# e non esce mai: se vLLM muore, il suo stderr resta leggibile invece di sparire
# insieme al container che Docker fa ripartire da capo. Senza questo, un crash in
# fase di parsing degli argomenti e' indistinguibile dall'attesa del download.
script = (
    # Suggerito da PyTorch stesso nel messaggio di OOM: riduce la frammentazione
    # dell'allocatore, che su 32 GB con 24,18 GiB di pesi conta.
    "export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; "
    "mkdir -p /log; : > /log/vllm.log; "
    # solo il server dei log in background: l'& applicato a tutta la catena ci
    # manderebbe anche il mkdir, con una corsa contro la prima scrittura del log
    "(python3 -m http.server 8001 --directory /log >/dev/null 2>&1 &); "
    "sleep 1; "
    f"{vllm} >> /log/vllm.log 2>&1; "
    # $? va catturato subito: dopo il primo echo conterrebbe l'esito dell'echo
    "CODICE=$?; "
    'printf "\\nvLLM uscito con codice %s\\n" "$CODICE" >> /log/vllm.log; '
    "tail -f /dev/null"
)

print(json.dumps({
    "name": f"qwen38-27b-{VAR}",
    "imageName": IMG,
    "cloudType": CLOUD, "computeType": "GPU",
    "gpuTypeIds": [GPU], "gpuCount": 1,
    "containerDiskInGb": int(DISCO), "volumeInGb": 0,
    "ports": ["8000/http", "8001/http"],
    "dockerEntrypoint": ["/bin/bash", "-c"],
    "dockerStartCmd": [script],
}))
