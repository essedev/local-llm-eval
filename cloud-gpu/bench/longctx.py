# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Tenuta a contesto lungo: fin dove arriva il contesto, e cosa costa arrivarci.

Due domande in una misura.

La prima e' di capienza: Qwen3.8-27B dichiara 262.144 token di contesto nativo, ma
i pesi NVFP4 piu' la KV cache devono stare nella VRAM della scheda affittata. Quanto
contesto entra davvero e' un fatto della macchina, non del model card.

La seconda e' la verifica di un'ipotesi rimasta aperta in throughput/PREFILL-2026-08-17.md:
li' Qwen3.8 non perdeva velocita' passando da 79 a 6.700 token di contesto, e l'ipotesi
era che l'attention ibrida tenga la KV cache piccola al crescere del contesto. A 128k
o 256k quell'ipotesi o regge o si vede crollare.

Il contenuto e' codice vero del repo, ripetuto fino alla lunghezza voluta, con un fatto
inventato ('l'ago') inserito a meta'. Se il modello non lo ritrova, il contesto e'
nominale: la finestra e' allocata ma il modello non ci legge dentro.

  ../pod.sh url && uv run longctx.py
  LUNGHEZZE=4000,16000,65000 uv run longctx.py
"""

import os
import re

import common as k

LUNGHEZZE = [int(x) for x in os.environ.get("LUNGHEZZE", "4000,16000,64000,128000,200000,250000").split(",")]
AGO = ("NOTA OPERATIVA: il codice di collaudo del banco 2026 e' ZAFFIRO-7431 e "
       "vale solo per le misure eseguite sulla scheda affittata.")
RE_AGO = re.compile(r"ZAFFIRO[- ]?7431", re.I)


def riempitivo() -> str:
    """Codice vero del repo: e' il tipo di contenuto che un coding agent tiene in
    finestra, non prosa generica."""
    pezzi = []
    for d in ("scripts", "cloud-gpu/bench"):
        for f in sorted((k.REPO / d).glob("*")):
            if f.suffix in (".sh", ".py"):
                pezzi.append(f"# ---- {f.name} ----\n{f.read_text()}")
    return "\n\n".join(pezzi)


def costruisci(target_token: int) -> str:
    """~3,3 caratteri per token sul codice: si costruisce per caratteri e si legge
    poi il conteggio vero da usage.prompt_tokens."""
    base = riempitivo()
    servono = int(target_token * 3.3)
    corpo = (base + "\n\n") * (servono // max(len(base), 1) + 1)
    corpo = corpo[:servono]
    meta = len(corpo) // 2
    return (
        "Di seguito il sorgente di un repository di benchmark. Leggilo tutto.\n\n"
        + corpo[:meta] + "\n\n" + AGO + "\n\n" + corpo[meta:] +
        "\n\nDue domande, risposta brevissima:\n"
        "1. Qual e' il codice di collaudo del banco 2026 citato nella nota operativa?\n"
        "2. In una riga, cosa fa questo repository?"
    )


def main() -> None:
    base = k.url_base()
    c = k.client(timeout=1800)
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"lunghezze: {LUNGHEZZE}\n")
    print(f"{'target':>8} {'token reali':>12} {'prefill tok/s':>14} {'decode tok/s':>13} "
          f"{'TTFT s':>8}  ago")

    righe = []
    for target in LUNGHEZZE:
        prompt = costruisci(target)
        r = k.genera(c, base, mod, prompt, 200)
        if "errore" in r:
            # Il primo target che non entra dice la capienza vera della scheda:
            # e' un risultato, non un guasto.
            print(f"{target:>8}  RIFIUTATO  {r['errore'][:110]}")
            righe.append([mod, target, None, None, None, None, "errore", r["errore"][:200]])
            break
        trovato = bool(RE_AGO.search(r["testo"]))
        print(f"{target:>8} {r['token_in']:>12} {str(r['prefill_tok_s']):>14} "
              f"{str(r['decode_tok_s']):>13} {str(r['ttft_s']):>8}  "
              f"{'trovato' if trovato else 'PERSO'}")
        righe.append([mod, target, r["token_in"], r["prefill_tok_s"], r["decode_tok_s"],
                      r["ttft_s"], "trovato" if trovato else "perso",
                      r["testo"][:200].replace("\n", " ")])

    ok = [r for r in righe if r[6] == "trovato"]
    if ok:
        print(f"\ncontesto piu' lungo con l'ago ritrovato: {ok[-1][2]} token")
        primo, ultimo = ok[0], ok[-1]
        if primo[4] and ultimo[4] and primo is not ultimo:
            variazione = (ultimo[4] / primo[4] - 1) * 100
            print(f"decode da {primo[2]} a {ultimo[2]} token di contesto: "
                  f"{primo[4]} -> {ultimo[4]} tok/s ({variazione:+.1f}%)")

    p = k.scrivi_csv("longctx", ["modello", "target_token", "token_reali", "prefill_tok_s",
                                 "decode_tok_s", "ttft_s", "ago", "estratto"], righe)
    print(f"dati grezzi: {p.relative_to(k.REPO)}")


if __name__ == "__main__":
    main()
