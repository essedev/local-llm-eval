# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Rampa di concorrenza: cosa succede quando piu' sessioni chiedono insieme.

Sul Mac questa misura non esiste, perche' mlx_lm.server serve una richiesta per volta.
E' l'unica cosa che una GPU affittata compra e il portatile no: il batching continuo.
Serve a rispondere a una domanda di costo, non di velocita': quante sessioni stanno
su una scheda da 0,69 $/h prima che il primo token diventi inaccettabile.

Il numero che conta non e' il throughput aggregato, che continua a salire: e' il TTFT,
che e' l'attesa che l'utente sente. La capacita' utilizzabile e' quella entro cui il
TTFT resta sotto la soglia, non quella di saturazione.

  ../pod.sh url && uv run ramp.py
  CONCORRENZE=1,4,16,64 uv run ramp.py
"""

import concurrent.futures as cf
import os
import statistics as st

import common as k

MAX_TOKENS = 200
CONCORRENZE = [int(x) for x in os.environ.get("CONCORRENZE", "1,2,4,8,16,32").split(",")]
SOGLIA_TTFT = 2.0   # secondi: oltre, l'attesa si nota


def una_sessione(base: str, mod: str) -> dict:
    """Un client per sessione, chiuso a fine richiesta: un pool condiviso
    serializzerebbe proprio cio' che vogliamo misurare."""
    with k.client() as c:
        return k.genera(c, base, mod, k.PROMPT_DECODE, MAX_TOKENS)


def main() -> None:
    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"rampa    : {CONCORRENZE}   max_tokens: {MAX_TOKENS}\n")

    print("warmup...", flush=True)
    k.genera(c, base, mod, k.PROMPT_DECODE, 64)

    righe = []
    print(f"{'sessioni':>8} {'decode/sess':>12} {'aggregato':>10} {'TTFT medio':>11} {'TTFT p95':>9}")
    for n in CONCORRENZE:
        with cf.ThreadPoolExecutor(max_workers=n) as ex:
            esiti = list(ex.map(lambda _: una_sessione(base, mod), range(n)))
        ok = [e for e in esiti if "errore" not in e and e["decode_tok_s"]]
        if not ok:
            print(f"{n:>8}  tutti falliti: {esiti[0].get('errore', '?')[:80]}")
            continue
        dec = st.mean(e["decode_tok_s"] for e in ok)
        ttft = [e["ttft_s"] for e in ok if e["ttft_s"]]
        ttft_medio = st.mean(ttft)
        ordinati = sorted(ttft)
        ttft_p95 = ordinati[min(len(ordinati) - 1, int(len(ordinati) * 0.95))]
        agg = dec * len(ok)
        print(f"{n:>8} {dec:>12.1f} {agg:>10.0f} {ttft_medio:>11.2f} {ttft_p95:>9.2f}")
        righe.append([mod, n, len(ok), round(dec, 1), round(agg, 0),
                      round(ttft_medio, 2), round(ttft_p95, 2)])

    utili = [r for r in righe if r[5] <= SOGLIA_TTFT]
    if utili:
        print(f"\nultima concorrenza con TTFT medio sotto {SOGLIA_TTFT}s: {utili[-1][1]} sessioni "
              f"({utili[-1][4]:.0f} tok/s aggregati)")

    p = k.scrivi_csv("ramp", ["modello", "sessioni", "riuscite", "decode_tok_s_sess",
                              "aggregato_tok_s", "ttft_medio_s", "ttft_p95_s"], righe)
    print(f"dati grezzi: {p.relative_to(k.REPO)}")


if __name__ == "__main__":
    main()
