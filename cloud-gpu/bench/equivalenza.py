# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Lo speculative decoding cambia l'output? Verifica byte a byte fra due pod.

La teoria dice di no: il drafter propone, il modello vero verifica ogni token e
accetta solo quelli che avrebbe generato lui. A temperatura 0 l'output deve essere
identico carattere per carattere.

throughput/MTP-2026-08-17.md dichiara questa verifica aperta ("per costruzione
dovrebbe essere identica ma non e' stato verificato qui"). Qui si chiude, perche'
le due configurazioni girano su due pod diversi e il confronto e' possibile solo
salvando gli output della prima e ripetendoli sulla seconda.

  # sul pod senza speculative
  uv run equivalenza.py salva base
  # sul pod con MTP
  uv run equivalenza.py salva mtp
  uv run equivalenza.py confronta base mtp

Se gli output differiscono, la teoria non regge su questa implementazione, ed e'
un fatto che va scritto: significa che lo speculative qui non e' gratis.
"""

import hashlib
import json
import sys

import common as k

SEED = 42
MAX_TOK = 300
PROMPT = [
    ("codice", "Scrivi una funzione Python che valida un IBAN italiano. Solo il codice."),
    ("elenco", "Elenca in ordine i primi 12 numeri primi, separati da virgola. Solo i numeri."),
    ("prosa", "Spiega in un paragrafo cos'e' la banda di memoria di una GPU e perche' "
              "limita la generazione di testo."),
    ("json", 'Restituisci un JSON con i campi id, title, author, status per tre libri '
             'italiani. status e\' uno fra to-read, reading, done. Solo il JSON.'),
]


def salva(etichetta: str) -> None:
    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"salvo    : {etichetta}   temperatura 0, seed {SEED}\n")

    out = {"modello": mod, "endpoint": base, "seed": SEED, "risposte": {}}
    for nome, prompt in PROMPT:
        body = {"model": mod, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.0, "seed": SEED, "max_tokens": MAX_TOK,
                "chat_template_kwargs": {"enable_thinking": False}}
        r = c.post(f"{base}/v1/chat/completions", json=body, timeout=300)
        if r.status_code != 200:
            print(f"  {nome:8} HTTP {r.status_code}: {r.text[:120]}")
            continue
        j = r.json()
        testo = j["choices"][0]["message"].get("content") or ""
        out["risposte"][nome] = {
            "testo": testo,
            "sha256": hashlib.sha256(testo.encode()).hexdigest()[:16],
            "token_out": j.get("usage", {}).get("completion_tokens"),
        }
        print(f"  {nome:8} {out['risposte'][nome]['token_out']:>4} token  "
              f"sha {out['risposte'][nome]['sha256']}")

    k.RISULTATI.mkdir(exist_ok=True)
    p = k.RISULTATI / f"equivalenza-{etichetta}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"\nsalvato: {p.relative_to(k.REPO)}")


def confronta(a: str, b: str) -> None:
    da = json.loads((k.RISULTATI / f"equivalenza-{a}.json").read_text())
    db = json.loads((k.RISULTATI / f"equivalenza-{b}.json").read_text())
    print(f"{a} : {da['modello']}")
    print(f"{b} : {db['modello']}\n")

    uguali = 0
    for nome, _ in PROMPT:
        ra, rb = da["risposte"].get(nome), db["risposte"].get(nome)
        if not ra or not rb:
            print(f"  {nome:8} assente in uno dei due")
            continue
        if ra["sha256"] == rb["sha256"]:
            print(f"  {nome:8} IDENTICO   sha {ra['sha256']}  ({ra['token_out']} token)")
            uguali += 1
            continue
        # Dove divergono conta: al primo token o dopo 200 e' una differenza diversa.
        ta, tb = ra["testo"], rb["testo"]
        i = next((n for n, (x, y) in enumerate(zip(ta, tb)) if x != y), min(len(ta), len(tb)))
        print(f"  {nome:8} DIVERSO    diverge al carattere {i} su {len(ta)}/{len(tb)}")
        print(f"           {a}: ...{ta[max(0, i - 40):i + 40]!r}")
        print(f"           {b}: ...{tb[max(0, i - 40):i + 40]!r}")
    print(f"\n{uguali}/{len(PROMPT)} identici.")
    if uguali == len(PROMPT):
        print("Lo speculative decoding e' senza perdita su questi prompt, come da teoria.")
    else:
        print("Gli output divergono: su questa implementazione lo speculative NON e' gratis.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if sys.argv[1] == "salva":
        salva(sys.argv[2] if len(sys.argv) > 2 else "senza-etichetta")
    elif sys.argv[1] == "confronta":
        confronta(sys.argv[2], sys.argv[3])
    else:
        raise SystemExit("uso: equivalenza.py salva <etichetta> | confronta <a> <b>")
