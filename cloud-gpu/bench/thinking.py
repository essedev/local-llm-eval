# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""Cosa costa il ragionamento, e cosa arriva davvero al client mentre pensa.

Nasce da un risultato del bench quality: con enable_thinking a true, quattro prompt
su cinque hanno bruciato l'intero budget di token producendo content vuoto. Il quinto
ha risposto bene, ma con 28,7 secondi di silenzio prima del primo carattere.

Le domande, nell'ordine in cui contano per chi ci attacca un agente:
  1. reasoning_content viene popolato, o il ragionamento sparisce?
  2. arriva in streaming, o il client resta muto finche' il modello non ha finito?
  3. quanti token servono davvero prima che cominci la risposta?
  4. reasoning_effort cambia quel numero?

Un agente che va in timeout dopo 30 secondi di silenzio non e' un agente rotto: e'
un agente che ha incontrato questo comportamento senza saperlo.

  ../pod.sh url && uv run thinking.py
"""

import time

import common as k

DOMANDA = ("Un pod costa 0,69 dollari l'ora e genera 61 token al secondo. "
           "Quanti token produce in un'ora e quanto costano mille token? "
           "Mostra i passaggi.")
BUDGET = 4000


def prova(c, base, mod, etichetta, thinking, effort=None, stream=True):
    body = {
        "model": mod,
        "messages": [{"role": "user", "content": DOMANDA}],
        "temperature": 0.0, "max_tokens": BUDGET, "stream": stream,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    if stream:
        body["stream_options"] = {"include_usage": True}
    if effort:
        body["reasoning_effort"] = effort

    t0 = time.perf_counter()
    if not stream:
        r = c.post(f"{base}/v1/chat/completions", json=body, timeout=600)
        dt = time.perf_counter() - t0
        if r.status_code != 200:
            return {"etichetta": etichetta, "errore": f"HTTP {r.status_code}: {r.text[:150]}"}
        ch = r.json()["choices"][0]
        m = ch["message"]
        u = r.json().get("usage", {})
        return {"etichetta": etichetta, "modo": "non-stream", "finish": ch.get("finish_reason"),
                "token_out": u.get("completion_tokens", 0), "totale_s": round(dt, 1),
                "char_content": len(m.get("content") or ""),
                "char_reasoning": len(m.get("reasoning_content") or m.get("reasoning") or ""),
                "primo_delta_s": None, "campi": ""}

    import json as _j
    campi: dict[str, int] = {}
    primo = None
    usage: dict = {}
    finish = None
    with c.stream("POST", f"{base}/v1/chat/completions", json=body, timeout=600) as r:
        if r.status_code != 200:
            return {"etichetta": etichetta, "errore": f"HTTP {r.status_code}"}
        for riga in r.iter_lines():
            if not riga.startswith("data: "):
                continue
            if riga[6:] == "[DONE]":
                break
            j = _j.loads(riga[6:])
            if j.get("usage"):
                usage = j["usage"]
            for ch in j.get("choices", []):
                finish = ch.get("finish_reason") or finish
                for nome, val in (ch.get("delta") or {}).items():
                    if val:
                        campi[nome] = campi.get(nome, 0) + 1
                        if primo is None and nome in ("content", "reasoning_content"):
                            primo = time.perf_counter() - t0
    return {"etichetta": etichetta, "modo": "stream", "finish": finish,
            "token_out": usage.get("completion_tokens", 0),
            "totale_s": round(time.perf_counter() - t0, 1),
            "char_content": campi.get("content", 0), "char_reasoning": campi.get("reasoning_content", 0),
            "primo_delta_s": round(primo, 1) if primo else None,
            "campi": " ".join(f"{n}:{v}" for n, v in sorted(campi.items()))}


def main() -> None:
    base = k.url_base()
    c = k.client(timeout=600)
    mod = k.modello(c, base)
    print(f"endpoint : {base}")
    print(f"modello  : {mod}   budget: {BUDGET} token\n")

    casi = [
        ("veloce, stream", False, None, True),
        ("veloce, non-stream", False, None, False),
        ("ragionante, stream", True, None, True),
        ("ragionante, non-stream", True, None, False),
        ("ragionante low, non-stream", True, "low", False),
        ("ragionante medium, non-stream", True, "medium", False),
    ]
    print(f"{'caso':30} {'modo':11} {'finish':10} {'out':>6} {'tot s':>7} "
          f"{'1o delta':>9} {'content':>8} {'reason':>7}")
    righe = []
    for eti, th, ef, st in casi:
        r = prova(c, base, mod, eti, th, ef, st)
        if "errore" in r:
            print(f"{eti:30} {r['errore']}")
            continue
        print(f"{eti:30} {r['modo']:11} {str(r['finish']):10} {r['token_out']:>6} "
              f"{r['totale_s']:>7} {str(r['primo_delta_s']):>9} "
              f"{r['char_content']:>8} {r['char_reasoning']:>7}")
        if r["campi"]:
            print(f"{'':30} delta per campo: {r['campi']}")
        righe.append([mod, eti, r["modo"], r["finish"], r["token_out"], r["totale_s"],
                      r["primo_delta_s"], r["char_content"], r["char_reasoning"]])

    p = k.scrivi_csv("thinking", ["modello", "caso", "modo", "finish_reason", "token_out",
                                  "totale_s", "primo_delta_s", "content", "reasoning"], righe)
    print(f"\ndati grezzi: {p.relative_to(k.REPO)}")
    print("Nota: in stream, content e reasoning contano i delta ricevuti, non i caratteri.")


if __name__ == "__main__":
    main()
