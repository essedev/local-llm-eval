# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Prefill: quanti token al secondo il modello legge, isolato dal decode.

Prompt lungo (~6.700 token, gli stessi due script del repo usati dal bench sul Mac)
e output tagliato a 16 token, cosi' il tempo misurato e' quasi tutto lettura.
Riferimento locale in throughput/PREFILL-2026-08-17.md: 214 tok/s su M5.

Prefill e decode hanno colli di bottiglia diversi, e non e' detto che una scheda
stia nello stesso ordine sui due assi: il prefill e' compute-bound, il decode
rilegge tutti i pesi a ogni token ed e' limitato dalla banda di memoria.

  ../pod.sh url && uv run prefill.py [--runs 5]
"""

import statistics as st
import sys

import common as k

RUNS = 3
MAX_TOKENS = 16


def main() -> None:
    runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else RUNS

    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    prompt = k.prompt_prefill()
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"prompt   : {len(prompt)} caratteri   run: {runs} (+1 warmup)\n")

    print("warmup...", flush=True)
    k.genera(c, base, mod, prompt, MAX_TOKENS)

    righe, prefills = [], []
    for i in range(1, runs + 1):
        r = k.genera(c, base, mod, prompt, MAX_TOKENS)
        if "errore" in r:
            print(f"run {i}: {r['errore']}")
            continue
        prefills.append(r["prefill_tok_s"])
        righe.append([mod, i, r["token_in"], r["ttft_s"], r["prefill_tok_s"],
                      r["decode_tok_s"], r["totale_s"]])
        print(f"run {i}: prefill {r['prefill_tok_s']} tok/s su {r['token_in']} token   "
              f"TTFT {r['ttft_s']}s")

    if not prefills:
        raise SystemExit("nessun run riuscito")

    media = st.mean(prefills)
    spread = (max(prefills) - min(prefills)) / media * 100
    print(f"\nprefill medio: {media:.0f} tok/s   spread {spread:.0f}%")
    print(f"contro M5 32 GB (214 tok/s, stesso modello 4-bit): {media / 214:.1f}x")

    p = k.scrivi_csv("prefill", ["modello", "run", "token_in", "ttft_s",
                                 "prefill_tok_s", "decode_tok_s", "totale_s"], righe)
    print(f"dati grezzi: {p.relative_to(k.REPO)}")


if __name__ == "__main__":
    main()
