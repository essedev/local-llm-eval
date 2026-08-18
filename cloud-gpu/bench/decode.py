# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Decode a stream singolo: quanti token al secondo escono con una richiesta sola.

E' il numero che si confronta riga per riga con throughput/THROUGHPUT-2026-08-17-1256.md,
dove lo stesso modello su M5 32 GB fa 8,0 tok/s. Stesso prompt, stesso numero di token
in uscita, stessa temperatura: cambia solo la macchina sotto.

  ../pod.sh url                      # esporta VLLM_URL
  uv run decode.py                   # 3 run
  uv run decode.py --runs 5
  uv run decode.py --thinking        # con il ragionamento acceso

Il primo run e' sempre piu' lento (cache dei kernel, CUDA graph, allocatore): viene
eseguito e scartato come warmup, non mediato dentro. Nel bench prefill sul Mac il
warmup del 35B valeva un fattore 2,3 sulla media.
"""

import statistics as st
import sys

import common as k

RUNS = 3
MAX_TOKENS = 400   # come il bench MLX


def main() -> None:
    runs = RUNS
    thinking = "--thinking" in sys.argv
    if "--runs" in sys.argv:
        runs = int(sys.argv[sys.argv.index("--runs") + 1])

    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"thinking : {'on' if thinking else 'off'}   run: {runs} (+1 warmup)   max_tokens: {MAX_TOKENS}\n")

    print("warmup...", flush=True)
    k.genera(c, base, mod, k.PROMPT_DECODE, MAX_TOKENS, thinking)

    righe, decodes = [], []
    for i in range(1, runs + 1):
        r = k.genera(c, base, mod, k.PROMPT_DECODE, MAX_TOKENS, thinking)
        if "errore" in r:
            print(f"run {i}: {r['errore']}")
            continue
        decodes.append(r["decode_tok_s"])
        righe.append([mod, "on" if thinking else "off", i, r["token_in"], r["token_out"],
                      r["ttft_s"], r["prefill_tok_s"], r["decode_tok_s"], r["totale_s"]])
        print(f"run {i}: decode {r['decode_tok_s']} tok/s   TTFT {r['ttft_s']}s   "
              f"out {r['token_out']} tok   totale {r['totale_s']}s")

    if not decodes:
        raise SystemExit("nessun run riuscito")

    media = st.mean(decodes)
    spread = (max(decodes) - min(decodes)) / media * 100
    print(f"\ndecode medio: {media:.1f} tok/s   min-max {min(decodes)}-{max(decodes)}   "
          f"spread {spread:.0f}%")
    print(f"contro M5 32 GB (8,0 tok/s, stesso modello 4-bit): {media / 8.0:.1f}x")

    p = k.scrivi_csv("decode", ["modello", "thinking", "run", "token_in", "token_out",
                                "ttft_s", "prefill_tok_s", "decode_tok_s", "totale_s"], righe)
    print(f"dati grezzi: {p.relative_to(k.REPO)}")


if __name__ == "__main__":
    main()
