"""Pezzi condivisi dai bench: client vLLM, misura di una singola generazione, CSV.

Non e' un bench: si importa, non si lancia. Ogni bench sta in un file suo e scrive
un CSV suo dentro results/, cosi' un giro parziale non sporca i risultati degli altri.

Le metriche sono le stesse di throughput/ sul Mac, per costruzione:
  prefill_tok_s   token del prompt / tempo al primo token
  decode_tok_s    (token generati - 1) / (tempo totale - TTFT)
Separarle e' l'unico modo di confrontare macchine diverse: il prefill e' compute-bound,
il decode e' memory-bound, e le due schede non stanno nello stesso ordine sui due assi.
"""

import csv
import json
import os
import pathlib
import time

import httpx

QUI = pathlib.Path(__file__).resolve().parent
RADICE = QUI.parent
RISULTATI = RADICE / "results"
REPO = RADICE.parent

# Stesso prompt corto del bench MLX (scripts/bench-throughput.sh): i numeri di
# decode sono confrontabili riga per riga con throughput/THROUGHPUT-*.md.
# Senza seed esplicito vLLM non e' riproducibile fra richieste nemmeno a
# temperatura 0: lo stesso task ha dato 2/3 e poi 3/3 in due esecuzioni identiche,
# con 2.516 e 1.901 token. Un bench di qualita' che non lo fissa misura anche il
# proprio rumore.
SEED = 42

PROMPT_DECODE = (
    "Scrivi una funzione Python che, dato un file JSON di eventi con campi timestamp "
    "e tipo, raggruppa gli eventi per giorno e restituisce un dizionario ordinato. "
    "Gestisci timestamp in formato ISO 8601 con timezone. Includi docstring e type hints."
)


def prompt_prefill() -> str:
    """Prompt lungo, identico a quello di scripts/bench-prefill.sh: due script del
    repo concatenati. Ricostruito dai file, non copiato, cosi' resta lo stesso se
    gli script cambiano."""
    pezzi = ["Leggi questo script bash e rispondi in una riga sola.", ""]
    for nome in ("run-local-2026-05-26.sh", "bench-throughput.sh"):
        pezzi.append((REPO / "scripts" / nome).read_text())
    pezzi += ["", "Domanda: in una riga, cosa fanno questi due script insieme?"]
    return "\n".join(pezzi)


def url_base() -> str:
    """VLLM_URL dall'ambiente, o ricostruito da POD_ID in .env.local."""
    if os.environ.get("VLLM_URL"):
        return os.environ["VLLM_URL"].rstrip("/")
    env = RADICE / ".env.local"
    if env.exists():
        for riga in env.read_text().splitlines():
            if riga.startswith("POD_ID="):
                pid = riga.split("=", 1)[1].strip()
                if pid:
                    return f"https://{pid}-8000.proxy.runpod.net"
    raise SystemExit(
        "Nessun endpoint: esporta VLLM_URL oppure crea il pod con ../pod.sh crea.")


def modello(c: httpx.Client, base: str) -> str:
    """Identifica cosa sta servendo l'endpoint.

    LLM_MODEL lo fissa a mano, e serve sui gateway: il pod serve un modello solo e
    /v1/models lo dichiara, mentre Vercel ne elenca 348 e il primo non e' il nostro."""
    if os.environ.get("LLM_MODEL"):
        return os.environ["LLM_MODEL"]
    r = c.get(f"{base}/v1/models", timeout=30)
    try:
        return r.json()["data"][0]["id"]
    except Exception:
        raise SystemExit(
            f"Su {base}/v1/models risponde HTTP {r.status_code}: {r.text[:200]}\n"
            "Se e' 404, vLLM sta ancora caricando i pesi: ../pod.sh log\n"
            "Su un gateway, fissa il modello con LLM_MODEL.")


def contesto_massimo(c: httpx.Client, base: str) -> int:
    """Il max_model_len con cui il server e' stato avviato, chiesto al server.

    Serve a non inventare budget di token: quanto puo' generare una richiesta lo
    decide la macchina su cui gira, non una costante scritta in un bench."""
    r = c.get(f"{base}/v1/models", timeout=30)
    try:
        return int(r.json()["data"][0]["max_model_len"])
    except (KeyError, IndexError, ValueError, TypeError):
        return 32768


def conta_token(c: httpx.Client, base: str, mod: str, testo: str) -> int:
    """Quanti token e' davvero il prompt, chiesto al tokenizer del server.

    Stimarli come caratteri diviso quattro sbaglia parecchio sul codice, e su un
    budget calcolato per differenza quell'errore diventa un HTTP 400."""
    try:
        r = c.post(f"{base}/tokenize", json={"model": mod, "prompt": testo}, timeout=60)
        return int(r.json()["count"])
    except Exception:
        return len(testo) // 3


def genera(c: httpx.Client, base: str, mod: str, prompt: str, max_tok: int,
           thinking: bool = False, temperatura: float = 0.0,
           effort: str | None = None, seed: int = SEED) -> dict:
    """Una richiesta in streaming, con TTFT e decode misurati separatamente.

    Il ragionamento va cercato su DUE nomi. La documentazione OpenAI-compatibile
    dice reasoning_content, ma vLLM 0.27.1 emette i delta su reasoning: guardarne
    uno solo fa sembrare il modello muto per tutto il thinking e produce un TTFT
    None. Misurato, non ipotizzato: bench/thinking.py."""
    body = {
        "model": mod,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperatura,
        "seed": seed,
        "max_tokens": max_tok,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    # Senza reasoning_effort esplicito Qwen3.8 usa il livello massimo e su task
    # brevi non converge: misurato in results/, va oltre 32.000 token senza
    # arrivare alla risposta. Con 'low' o 'medium' chiude in ~3.000.
    if effort:
        body["reasoning_effort"] = effort
    t0 = time.perf_counter()
    ttft = None
    usage: dict = {}
    testo: list[str] = []
    ragionamento: list[str] = []
    motivo: list[str | None] = [None]
    with c.stream("POST", f"{base}/v1/chat/completions", json=body) as r:
        if r.status_code != 200:
            return {"errore": f"HTTP {r.status_code}: {r.read()[:300]!r}"}
        for riga in r.iter_lines():
            if not riga.startswith("data: "):
                continue
            dato = riga[6:]
            if dato == "[DONE]":
                break
            j = json.loads(dato)
            if j.get("usage"):
                usage = j["usage"]
            for ch in j.get("choices", []):
                if ch.get("finish_reason"):
                    motivo[0] = ch["finish_reason"]
                delta = ch.get("delta") or {}
                if delta.get("content"):
                    testo.append(delta["content"])
                rag = delta.get("reasoning_content") or delta.get("reasoning")
                if rag:
                    ragionamento.append(rag)
                if (delta.get("content") or rag) and ttft is None:
                    ttft = time.perf_counter() - t0
    tot = time.perf_counter() - t0
    n_in = usage.get("prompt_tokens", 0)
    n_out = usage.get("completion_tokens", 0)
    decode = tot - (ttft or 0)
    return {
        "testo": "".join(testo),
        "ragionamento": "".join(ragionamento),
        # 'length' vuol dire budget finito prima della risposta: in modalita'
        # ragionante e' un esito normale e va distinto da una risposta vuota.
        "finish": motivo[0],
        "token_in": n_in,
        "token_out": n_out,
        "ttft_s": round(ttft, 3) if ttft else None,
        "totale_s": round(tot, 2),
        "prefill_tok_s": round(n_in / ttft, 1) if ttft and n_in else None,
        "decode_tok_s": round((n_out - 1) / decode, 1) if n_out > 1 and decode > 0 else None,
    }


def client(timeout: float = 900.0) -> httpx.Client:
    """Client per l'endpoint sotto misura.

    LLM_API_KEY serve per gli endpoint autenticati (OpenRouter, Vercel AI Gateway):
    sul pod non serve perche' vLLM gira senza --api-key. Cosi' gli stessi bench
    valgono per una GPU propria e per un gateway, che e' il confronto che interessa."""
    intestazioni = {"User-Agent": "local-llm-eval-bench"}
    chiave = os.environ.get("LLM_API_KEY")
    if chiave:
        intestazioni["Authorization"] = f"Bearer {chiave}"
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=30.0), headers=intestazioni)


def scrivi_csv(nome: str, intestazione: list[str], righe: list[list]) -> pathlib.Path:
    RISULTATI.mkdir(exist_ok=True)
    stamp = time.strftime("%Y-%m-%d-%H%M")
    percorso = RISULTATI / f"{nome}-{stamp}.csv"
    with percorso.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(intestazione)
        w.writerows(righe)
    return percorso
