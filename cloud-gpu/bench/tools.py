# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Tool calling: verifica che il parser configurato restituisca davvero tool_calls.

Perche' e' un bench e non un dettaglio di deployment: col parser sbagliato vLLM non
sbaglia. Restituisce HTTP 200, tool_calls a null e il markup del tool call dentro
content. Nessun errore, nessun log: l'agente riceve una risposta valida e vuota e
smette semplicemente di usare gli strumenti. E' il guasto che in una demo si manifesta
come "l'assistente non cerca piu'".

Quattro prove, in ordine di quanto rompono:
  1. chiamata singola          il modello sceglie il tool e compila gli argomenti
  2. argomenti validi          gli argomenti sono JSON e hanno i campi giusti
  3. giro completo             il modello usa il risultato del tool nella risposta
  4. chiamate parallele        due tool nello stesso turno, se il modello li propone
  5. nessun tool necessario    non inventa chiamate quando la domanda non le richiede

  ../pod.sh url && uv run tools.py
"""

import json

import httpx

import common as k

TOOLS = [
    {"type": "function", "function": {
        "name": "cerca_libro",
        "description": "Cerca un libro nel catalogo per titolo e restituisce autore e stato.",
        "parameters": {"type": "object", "properties": {
            "titolo": {"type": "string", "description": "Titolo, anche parziale"}},
            "required": ["titolo"]}}},
    {"type": "function", "function": {
        "name": "aggiorna_stato",
        "description": "Cambia lo stato di lettura di un libro.",
        "parameters": {"type": "object", "properties": {
            "id": {"type": "integer"},
            "status": {"type": "string", "enum": ["to-read", "reading", "done"]}},
            "required": ["id", "status"]}}},
]


def chiama(c: httpx.Client, base: str, mod: str, messaggi: list, tools=None,
           thinking: bool = False) -> dict:
    body = {"model": mod, "messages": messaggi, "temperature": 0.0, "max_tokens": 1200,
            "chat_template_kwargs": {"enable_thinking": thinking}}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    r = c.post(f"{base}/v1/chat/completions", json=body, timeout=300)
    if r.status_code != 200:
        return {"errore": f"HTTP {r.status_code}: {r.text[:300]}"}
    return r.json()["choices"][0]["message"]


def esito(nome: str, ok: bool, dettaglio: str = "") -> tuple[str, bool, str]:
    print(f"  {'ok  ' if ok else 'FALLITO'} {nome}" + (f"   {dettaglio}" if dettaglio else ""))
    return (nome, ok, dettaglio)


def main() -> None:
    base = k.url_base()
    c = k.client()
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}\n")
    ris = []

    # 1-2. chiamata singola e argomenti
    m = chiama(c, base, mod,
               [{"role": "user", "content": "Che stato ha il libro 'Il nome della rosa'? "
                                            "Usa gli strumenti, non rispondere a memoria."}],
               TOOLS)
    if "errore" in m:
        raise SystemExit(m["errore"])
    tc = m.get("tool_calls") or []
    ris.append(esito("1. tool_calls popolato", bool(tc),
                     "" if tc else f"content: {(m.get('content') or '')[:120]!r}"))
    if not tc:
        # E' il sintomo esatto del parser sbagliato: content pieno, tool_calls vuoto.
        print("\n  Il parser non sta estraendo le chiamate. Controlla che il pod sia partito")
        print("  con --enable-auto-tool-choice --tool-call-parser qwen3_coder: ../pod.sh log")
        salva(ris)
        return

    fn = tc[0]["function"]
    try:
        args = json.loads(fn["arguments"])
        args_ok = fn["name"] == "cerca_libro" and "titolo" in args
    except json.JSONDecodeError:
        args, args_ok = {}, False
    ris.append(esito("2. argomenti JSON validi e completi", args_ok,
                     f"{fn['name']}({fn['arguments'][:80]})"))

    # 3. giro completo: il risultato del tool torna al modello
    messaggi = [
        {"role": "user", "content": "Che stato ha il libro 'Il nome della rosa'? "
                                    "Usa gli strumenti, non rispondere a memoria."},
        {"role": "assistant", "tool_calls": tc, "content": m.get("content") or ""},
        {"role": "tool", "tool_call_id": tc[0].get("id", "0"),
         "content": json.dumps({"id": 7, "title": "Il nome della rosa",
                                "author": "Umberto Eco", "status": "reading"})},
    ]
    m2 = chiama(c, base, mod, messaggi, TOOLS)
    testo2 = (m2.get("content") or "") if "errore" not in m2 else ""
    usa = "reading" in testo2 or "lettura" in testo2.lower()
    ris.append(esito("3. usa il risultato del tool nella risposta", usa, testo2[:110].replace("\n", " ")))

    # 4. chiamate parallele nello stesso turno
    m3 = chiama(c, base, mod,
                [{"role": "user", "content": "Cerca 'Il nome della rosa' e 'Se questo e' un uomo', "
                                             "poi dimmi cosa hai trovato. Usa gli strumenti."}],
                TOOLS)
    n_par = len(m3.get("tool_calls") or []) if "errore" not in m3 else 0
    ris.append(esito("4. chiamate multiple nello stesso turno", n_par >= 2,
                     f"{n_par} tool_calls"))

    # 5. non inventa chiamate quando non servono
    m4 = chiama(c, base, mod,
                [{"role": "user", "content": "In una riga: cos'e' un enum in programmazione?"}],
                TOOLS)
    niente = not (m4.get("tool_calls") or []) if "errore" not in m4 else False
    ris.append(esito("5. non chiama tool quando non servono", niente,
                     (m4.get("content") or "")[:90].replace("\n", " ")))

    salva(ris)


def salva(ris: list) -> None:
    p = k.scrivi_csv("tools", ["prova", "esito", "dettaglio"],
                     [[n, "ok" if ok else "fallito", d] for n, ok, d in ris])
    ok = sum(1 for _, o, _ in ris if o)
    print(f"\n{ok}/{len(ris)} prove superate")
    print(f"dati grezzi: {p.relative_to(k.REPO)}")


if __name__ == "__main__":
    main()
