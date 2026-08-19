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

  ../pod.sh url && uv run quality.py                    # entrambe le modalita'
  uv run quality.py --solo-veloce                       # solo thinking off
  uv run quality.py --solo-ragionante                    # solo thinking on
  uv run quality.py --effort low                        # livello di ragionamento
  uv run quality.py --budget 8000                       # tetto esplicito, se serve
  uv run quality.py --prompt backend-spec

Sul budget in modalita' ragionante: Qwen3.8 ragiona a lungo, e con un budget corto
esaurisce i token dentro il ragionamento senza arrivare alla risposta. Quella non e'
una risposta sbagliata, e' una risposta troncata, e contarla come zero porta a
concludere che il ragionamento peggiora il modello quando si e' solo misurato un
limite che ci si e' imposti da soli.

Per questo il budget del ragionamento NON e' una costante di questo file: e' tutto
lo spazio che il contesto del server lascia dopo il prompt, chiesto al server stesso.
Chi vuole un tetto lo mette con --budget, ma il default e' lasciar finire.
"""

import sys

import common as k
import prompts as pr


def main() -> None:
    solo = None
    if "--prompt" in sys.argv:
        solo = sys.argv[sys.argv.index("--prompt") + 1]
    modalita = [False, True]
    if "--solo-veloce" in sys.argv:
        modalita = [False]
    elif "--solo-ragionante" in sys.argv:
        modalita = [True]
    # Budget fisso per il ragionamento se richiesto, invece del multiplo del task.
    budget_fisso = None
    if "--budget" in sys.argv:
        budget_fisso = int(sys.argv[sys.argv.index("--budget") + 1])
    effort = sys.argv[sys.argv.index("--effort") + 1] if "--effort" in sys.argv else None

    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    contesto = k.contesto_massimo(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}")
    print(f"effort   : {effort or 'default (non converge sui task brevi)'}")
    print(f"contesto : {contesto} token"
          + (f"   budget ragionamento forzato a {budget_fisso}" if budget_fisso
             else "   budget ragionamento: tutto lo spazio dopo il prompt") + "\n")

    righe, doc = [], [f"# Repertorio di prompt su {mod}", "",
                      f"Endpoint `{base}`. Modalita': "
                      + ", ".join("ragionante" if m else "veloce" for m in modalita), ""]

    for chiave, categoria, max_tok, prompt, controlli in pr.SUITE:
        if solo and chiave != solo:
            continue
        doc += [f"## {chiave} ({categoria})", ""]
        for thinking in modalita:
            eti = "ragionante" if thinking else "veloce"
            if not thinking:
                budget = max_tok
            elif budget_fisso:
                budget = budget_fisso
            else:
                # Tutto lo spazio che resta: 4 caratteri per token e' una stima
                # grossolana del prompt, il margine copre l'errore.
                budget = max(2000, contesto - k.conta_token(c, base, mod, prompt) - 512)
            r = k.genera(c, base, mod, prompt, budget, thinking, effort=effort)
            if "errore" in r:
                print(f"{chiave:20} {eti:11} ERRORE {r['errore'][:90]}")
                doc += [f"### {eti}", "", f"ERRORE: {r['errore']}", ""]
                continue

            esiti = controlli(r["testo"])
            passati = sum(1 for _, ok in esiti if ok)
            # Due modi di non avere una risposta che NON sono una risposta sbagliata:
            #   length  il budget e' finito dentro il ragionamento
            #   error   lo stream si e' rotto (visto sul gateway Vercel con
            #           max_tokens alti: la connessione cade a meta' ragionamento)
            # In entrambi i casi la riga misura l'infrastruttura, non il modello.
            troncato = r["finish"] in ("length", "error") and not r["testo"].strip()
            tok_rag = len(r["ragionamento"])
            # ttft e decode restano None quando il modello non emette un solo delta
            # di testo: succede davvero, ed e' un dato, non un caso da far esplodere.
            print(f"{chiave:20} {eti:11} {str(r['decode_tok_s']):>6} tok/s  "
                  f"TTFT {str(r['ttft_s']):>6}s  out {r['token_out']:>5}  "
                  f"ragion. {tok_rag:>6} char  {str(r['finish']):>6}  "
                  f"controlli {passati}/{len(esiti)}")
            if r["token_out"] and not r["testo"]:
                print(f"{'':20} {'':11} budget esaurito nel ragionamento: "
                      f"{r['token_out']} token, zero risposta")
            if troncato:
                causa = ("stream interrotto" if r["finish"] == "error"
                         else f"budget finito dopo {r['token_out']} token")
                print(f"{'':20} {'':11} SENZA RISPOSTA ({r['finish']}): {causa}, "
                      f"{tok_rag} char di ragionamento. Escluso dal punteggio")
            else:
                for nome, ok in esiti:
                    if not ok:
                        print(f"{'':20} {'':11} manca: {nome}")

            righe.append([mod, chiave, categoria, eti, effort or "default",
                          r["token_in"], r["token_out"],
                          len(r["ragionamento"]), r["finish"],
                          "si" if troncato else "no", r["ttft_s"],
                          r["prefill_tok_s"], r["decode_tok_s"], r["totale_s"],
                          "" if troncato else passati, len(esiti)])

            doc += [f"### {eti}", "",
                    f"`{r['decode_tok_s']} tok/s`, TTFT `{r['ttft_s']}s`, "
                    f"{r['token_out']} token in uscita, {r['totale_s']}s totali, "
                    f"finish `{r['finish']}`. "
                    + ("**Troncato nel ragionamento: escluso dal punteggio.**"
                       if troncato else f"Controlli superati: {passati}/{len(esiti)}."), ""]
            for nome, ok in esiti:
                doc.append(f"- {'ok  ' if ok else 'NO  '} {nome}")
            doc.append("")
            if r["ragionamento"]:
                doc += ["<details><summary>ragionamento</summary>", "",
                        "```", r["ragionamento"].strip(), "```", "", "</details>", ""]
            doc += ["```", r["testo"].strip(), "```", ""]

    p = k.scrivi_csv("quality", ["modello", "prompt", "categoria", "modalita", "effort", "token_in",
                                 "token_out", "char_ragionamento", "finish_reason", "troncato",
                                 "ttft_s", "prefill_tok_s", "decode_tok_s", "totale_s",
                                 "controlli_ok", "controlli_tot"], righe)
    md = p.with_suffix(".md")
    md.write_text("\n".join(doc))
    print(f"\ndati grezzi : {p.relative_to(k.REPO)}")
    print(f"output integrali: {md.relative_to(k.REPO)}  <- da leggere")


if __name__ == "__main__":
    main()
