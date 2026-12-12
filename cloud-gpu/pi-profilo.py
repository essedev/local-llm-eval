"""Genera il profilo di configurazione con cui pi parla al pod.

Perché esiste: il baseUrl del pod cambia a ogni creazione, e l'id del modello
deve combaciare esattamente con quello che vLLM dichiara, altrimenti pi manda
un id sconosciuto e il 404 sembra un problema di rete. Invece di duplicare qui
la mappa delle varianti di payload.py, l'id e il contesto si leggono dal
server: la fonte di verità è chi sta servendo.

Il profilo è una PI_CODING_AGENT_DIR separata, non la config personale in
~/.pi/agent: dentro non ci sono estensioni, skill né settings, quindi
l'harness della misura è questo file e non lo stato del laptop.

Uso: pi-profilo.py <url-del-pod> [thinking|no-thinking]
"""

import json
import os
import sys
import urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
PROFILO = os.path.join(QUI, "pi-profilo")

URL = sys.argv[1].rstrip("/")
MODO = sys.argv[2] if len(sys.argv) > 2 else "no-thinking"

# Valori raccomandati dalla model card di Qwen3.8-27B, uno per modalità. Non sono
# i default di vLLM: senza fissarli la misura eredita i default del server, che
# non coincidono con quelli di LM Studio e rendono incomparabili M5 e GPU.
SAMPLING = {
    "thinking": {"temperature": 1.0, "top_p": 0.95, "top_k": 20,
                 "min_p": 0.0, "presence_penalty": 0.0},
    # enable_thinking va passato di qui e non da compat.chatTemplateKwargs: con
    # reasoning=false pi salta del tutto la logica del thinking e non manda nulla,
    # mentre il chat template di Qwen3.8 ha il ragionamento acceso di suo. Senza
    # questa riga il profilo "no-thinking" misurerebbe un modello che ragiona.
    # samplingParams finisce verbatim nel body, quindi ci passa qualunque campo.
    # Verificato leggendo il body ricevuto da un server finto, non dalla doc.
    "no-thinking": {"temperature": 0.7, "top_p": 0.80, "top_k": 20,
                    "min_p": 0.0, "presence_penalty": 1.5,
                    "chat_template_kwargs": {"enable_thinking": False}},
}
if MODO not in SAMPLING:
    sys.exit(f"modalità sconosciuta: {MODO} (thinking | no-thinking)")

# Tetto sull'output. 8192 è il valore usato dalle run locali: si tiene uguale per
# confrontabilità, non perché il modello non possa produrre di più.
MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "8192"))

# Lo User-Agent non e' cosmetico: il proxy di RunPod risponde 403 alle richieste
# che non ne dichiarano uno, e urllib di suo manda "Python-urllib/3.x".
_req = urllib.request.Request(f"{URL}/v1/models", headers={"User-Agent": "pi-profilo"})
with urllib.request.urlopen(_req, timeout=30) as r:
    servito = json.load(r)["data"][0]

modello = servito["id"]
# vLLM riporta il contesto con cui è partito davvero, che può differire dal CTX
# chiesto alla creazione se la scheda non ci stava dentro.
contesto = servito.get("max_model_len") or 262144

# La chiave conta solo se vLLM è partito con --api-key. Il file resta senza
# segreti: si scrive il nome della variabile, che pi risolve a ogni richiesta.
chiave = "$VLLM_API_KEY" if os.environ.get("VLLM_API_KEY") else "pod-no-key"

provider = {
    "baseUrl": f"{URL}/v1",
    "api": "openai-completions",
    "apiKey": chiave,
    "compat": {
        "supportsDeveloperRole": False,
        "supportsReasoningEffort": False,
    },
    "models": [{
        "id": modello,
        "name": f"{modello} (pod, {MODO})",
        "reasoning": MODO == "thinking",
        "input": ["text"],
        "contextWindow": contesto,
        "maxTokens": MAX_TOKENS,
        "samplingParams": SAMPLING[MODO],
        # Il pod si paga a ore, non a token: il costo vero lo tiene './pod.sh stato'.
        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
    }],
}

if MODO == "thinking":
    # Con il thinking acceso ci pensa pi: manda enable_thinking e preserve_thinking
    # a ogni richiesta. Nell'altra modalità il campo sta nei samplingParams.
    provider["compat"]["thinkingFormat"] = "qwen-chat-template"

os.makedirs(PROFILO, exist_ok=True)
percorso = os.path.join(PROFILO, "models.json")
with open(percorso, "w") as f:
    json.dump({"providers": {"vllm-pod": provider}}, f, indent=2)
    f.write("\n")

print(f"profilo pi : {percorso}")
print(f"modello    : {modello}")
print(f"contesto   : {contesto}  output max: {MAX_TOKENS}")
print(f"modalità   : {MODO}  sampling: {SAMPLING[MODO]}")
