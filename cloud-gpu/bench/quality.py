# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Il repertorio di prompt veri, con e senza ragionamento, output salvati per intero.

I bench di throughput dicono quanti token escono. Questo dice se sono i token giusti,
e quanto costa il pensiero: su Qwen3.8 il thinking e' acceso di default e produce token
che l'utente non legge ma paga in secondi. Qui si misura quel prezzo su cinque task veri
(generazione breve, backend completo su SPEC, aritmetica di costo, lettura di codice,
prosa tecnica italiana) e si controlla che l'output non sia sbagliato in modo evidente.

I controlli automatici sono deboli di proposito: fanno emergere il fallimento grosso.
Il giudizio resta nella lettura degli output integrali, che finiscono in results/.

  ../pod.sh url && uv run quality.py                # entrambe le modalita'
  uv run quality.py --solo-veloce                   # solo thinking off
  uv run quality.py --prompt backend-spec
"""

import sys

import common as k
import prompts as pr


def main() -> None:
    solo = None
    if "--prompt" in sys.argv:
        solo = sys.argv[sys.argv.index("--prompt") + 1]
    modalita = [False] if "--solo-veloce" in sys.argv else [False, True]

    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}\n")

    righe, doc = [], [f"# Repertorio di prompt su {mod}", "",
                      f"Endpoint `{base}`. Modalita': "
                      + ", ".join("ragionante" if m else "veloce" for m in modalita), ""]

    for chiave, categoria, max_tok, prompt, controlli in pr.SUITE:
        if solo and chiave != solo:
            continue
        doc += [f"## {chiave} ({categoria})", ""]
        for thinking in modalita:
            eti = "ragionante" if thinking else "veloce"
            # max_tokens alzato in modalita' ragionante: il thinking consuma budget
            # prima che cominci la risposta, e troncare a meta' ragionamento darebbe
            # un output vuoto che sembrerebbe un fallimento del modello.
            budget = max_tok * 3 if thinking else max_tok
            r = k.genera(c, base, mod, prompt, budget, thinking)
            if "errore" in r:
                print(f"{chiave:20} {eti:11} ERRORE {r['errore'][:90]}")
                doc += [f"### {eti}", "", f"ERRORE: {r['errore']}", ""]
                continue

            esiti = controlli(r["testo"])
            passati = sum(1 for _, ok in esiti if ok)
            tok_rag = len(r["ragionamento"])
            print(f"{chiave:20} {eti:11} {r['decode_tok_s']:>6} tok/s  "
                  f"TTFT {r['ttft_s']:>5}s  out {r['token_out']:>5}  "
                  f"ragionamento {tok_rag:>6} char  controlli {passati}/{len(esiti)}")
            for nome, ok in esiti:
                if not ok:
                    print(f"{'':20} {'':11} manca: {nome}")

            righe.append([mod, chiave, categoria, eti, r["token_in"], r["token_out"],
                          len(r["ragionamento"]), r["ttft_s"], r["prefill_tok_s"],
                          r["decode_tok_s"], r["totale_s"], passati, len(esiti)])

            doc += [f"### {eti}", "",
                    f"`{r['decode_tok_s']} tok/s`, TTFT `{r['ttft_s']}s`, "
                    f"{r['token_out']} token in uscita, {r['totale_s']}s totali. "
                    f"Controlli superati: {passati}/{len(esiti)}.", ""]
            for nome, ok in esiti:
                doc.append(f"- {'ok  ' if ok else 'NO  '} {nome}")
            doc.append("")
            if r["ragionamento"]:
                doc += ["<details><summary>ragionamento</summary>", "",
                        "```", r["ragionamento"].strip(), "```", "", "</details>", ""]
            doc += ["```", r["testo"].strip(), "```", ""]

    p = k.scrivi_csv("quality", ["modello", "prompt", "categoria", "modalita", "token_in",
                                 "token_out", "char_ragionamento", "ttft_s", "prefill_tok_s",
                                 "decode_tok_s", "totale_s", "controlli_ok", "controlli_tot"], righe)
    md = p.with_suffix(".md")
    md.write_text("\n".join(doc))
    print(f"\ndati grezzi : {p.relative_to(k.REPO)}")
    print(f"output integrali: {md.relative_to(k.REPO)}  <- da leggere")


if __name__ == "__main__":
    main()
