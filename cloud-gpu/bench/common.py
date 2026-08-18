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
    """Identifica cosa sta servendo l'endpoint, e verifica che sia davvero vLLM:
    sul proxy RunPod un 404 vuol dire che i pesi non hanno finito di caricare."""
    r = c.get(f"{base}/v1/models", timeout=30)
    try:
        return r.json()["data"][0]["id"]
    except Exception:
        raise SystemExit(
            f"Su {base}/v1/models risponde HTTP {r.status_code}: {r.text[:200]}\n"
            "Se e' 404, vLLM sta ancora caricando i pesi: ../pod.sh log")


def genera(c: httpx.Client, base: str, mod: str, prompt: str, max_tok: int,
           thinking: bool = False, temperatura: float = 0.0) -> dict:
    """Una richiesta in streaming, con TTFT e decode misurati separatamente.

    Conta sia content sia reasoning_content: con --reasoning-parser qwen3 il
    ragionamento arriva sul secondo campo, e ignorarlo farebbe sembrare il modello
    muto per tutta la fase di thinking."""
    body = {
        "model": mod,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperatura,
        "max_tokens": max_tok,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    t0 = time.perf_counter()
    ttft = None
    usage: dict = {}
    testo: list[str] = []
    ragionamento: list[str] = []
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
                delta = ch.get("delta") or {}
                if delta.get("content"):
                    testo.append(delta["content"])
                if delta.get("reasoning_content"):
                    ragionamento.append(delta["reasoning_content"])
                if (delta.get("content") or delta.get("reasoning_content")) and ttft is None:
                    ttft = time.perf_counter() - t0
    tot = time.perf_counter() - t0
    n_in = usage.get("prompt_tokens", 0)
    n_out = usage.get("completion_tokens", 0)
    decode = tot - (ttft or 0)
    return {
        "testo": "".join(testo),
        "ragionamento": "".join(ragionamento),
        "token_in": n_in,
        "token_out": n_out,
        "ttft_s": round(ttft, 3) if ttft else None,
        "totale_s": round(tot, 2),
        "prefill_tok_s": round(n_in / ttft, 1) if ttft and n_in else None,
        "decode_tok_s": round((n_out - 1) / decode, 1) if n_out > 1 and decode > 0 else None,
    }


def client(timeout: float = 900.0) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=30.0))


def scrivi_csv(nome: str, intestazione: list[str], righe: list[list]) -> pathlib.Path:
    RISULTATI.mkdir(exist_ok=True)
    stamp = time.strftime("%Y-%m-%d-%H%M")
    percorso = RISULTATI / f"{nome}-{stamp}.csv"
    with percorso.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(intestazione)
        w.writerows(righe)
    return percorso
