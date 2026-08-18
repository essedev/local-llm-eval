# cloud-gpu - Qwen3.8-27B su una GPU affittata a ore

Lo stesso modello che `throughput/` misura su MacBook Pro M5 32 GB, servito da vLLM su
una GPU nvidia noleggiata al minuto. La domanda e' una sola: **quanto rende, e quanto
costa, spostare su una scheda affittata il modello che sul portatile fa 8,0 token/s.**

RunPod e' un banco di prova, non un fornitore. Serve una GPU a ore, non una piattaforma:
i numeri valgono per la scheda, non per RunPod. L'impianto e' ridotto all'osso: uno
script per il ciclo di vita del pod e bench che non sanno dove gira vLLM.

## La scheda scelta, e perche'

Il decode di un modello **denso** e' limitato dalla banda di memoria: a ogni token la GPU
rilegge tutti i pesi. Con i pesi NVFP4 di Qwen3.8-27B a ~15,6 GB, il tetto teorico e'
banda diviso pesi. Prezzi letti dall'API RunPod il **2026-08-18**, community o secure a
seconda di dove la scheda esiste.

| GPU | VRAM | Arch | Banda | NVFP4 nativo | community | secure | Tetto teorico |
|---|---|---|---|---|---|---|---|
| **RTX 5090** | 32 GB | SM120 | **1792 GB/s** | si | **0,69** | 0,99 | ~115 tok/s |
| RTX PRO 4500 Blackwell | 32 GB | SM120 | 896 GB/s | si | non allocabile | 0,72 | ~57 tok/s |
| RTX PRO 5000 Blackwell | 48 GB | SM120 | 1344 GB/s | si | 0,82 | 0,96 | ~86 tok/s |
| RTX 6000 Ada | 48 GB | SM89 | 960 GB/s | **no**, ricade su Marlin | 0,74 | 0,84 | ~34 tok/s in FP8 |
| L40S | 48 GB | SM89 | 864 GB/s | **no** | 0,79 | 0,99 | ~31 tok/s in FP8 |
| RTX PRO 6000 Blackwell | 96 GB | SM120 | 1792 GB/s | si | 1,69 | 2,09 | ~115 tok/s, 262k comodo |

Tutto cio' che e' **Ada esce due volte**: meta' banda e NVFP4 senza kernel nativi, che
ricade sul percorso Marlin. Sotto il dollaro restano solo schede Blackwell.

Scelta: **RTX 5090 su community cloud, 0,69 $/h**. E' la banda piu' alta sotto il dollaro,
ed e' anche piu' economica dell'unica alternativa piu' lenta che sia davvero allocabile.

> **Il prezzo in tabella non e' il prezzo che paghi.** Il campo `communityPrice` dell'API
> esiste anche per schede che su community non hanno nessuna macchina: la PRO 4500 Blackwell
> quota 0,34 e poi `create pod` risponde `no instances currently available`. Il flag da
> guardare e' `communityCloud`, non il prezzo. Su secure la stessa scheda costa 0,72, cioe'
> piu' della 5090 che va il doppio. **Verifica sempre `./pod.sh stato` subito dopo la
> creazione: `costPerHr` e' l'unico numero vero.**

## La configurazione servita

Checkpoint `Inferact/Qwen3.8-27B-NVFP4`: fra le quantizzazioni NVFP4 pubblicate e' quella
con l'accettazione MTP piu' alta (0,897 contro 0,788 di unsloth), e l'accettazione e'
cio' che decide quanto rende lo speculative decoding.

```
--tensor-parallel-size 1        una scheda sola: nessun all-reduce da pagare
--max-model-len 262144          contesto nativo del modello
--kv-cache-dtype fp8            dimezza la KV cache, che qui e' il vincolo
--reasoning-parser qwen3        separa il thinking dal contenuto
--enable-auto-tool-choice --tool-call-parser qwen3_coder
```

**I due flag dei tool non sono un dettaglio di deployment.** Col parser sbagliato vLLM
non da' errore: restituisce HTTP 200, `tool_calls: null` e il markup della chiamata dentro
`content`. L'agente riceve una risposta valida e vuota e smette di usare gli strumenti,
senza una riga di log. `bench/tools.py` esiste per questo e va lanciato per primo.

## I bench

Uno per file, un CSV per file dentro `results/`: un giro parziale non sporca gli altri.
I primi due hanno un termine di paragone diretto sul Mac, e usano lo stesso prompt.

| Bench | Cosa misura | Riferimento locale |
|---|---|---|
| `tools.py` | Il tool calling funziona davvero: chiamata, argomenti, giro completo, chiamate parallele, e che non ne inventi quando non servono | - |
| `decode.py` | Token al secondo in generazione, stream singolo | 8,0 tok/s, `throughput/THROUGHPUT-2026-08-17-1256.md` |
| `prefill.py` | Token al secondo in lettura del prompt, isolati dal decode | 214 tok/s, `throughput/PREFILL-2026-08-17.md` |
| `quality.py` | Cinque task veri (backend su SPEC, aritmetica di costo, lettura di codice, prosa tecnica italiana) con e senza ragionamento. Output integrali salvati | - |
| `longctx.py` | Fin dove arriva il contesto sulla scheda, e se il modello ci legge dentro davvero (un fatto inventato inserito a meta' prompt) | ipotesi aperta in `PREFILL-2026-08-17.md` |
| `ramp.py` | Rampa di concorrenza: quante sessioni stanno su una scheda prima che il primo token diventi inaccettabile | non misurabile in locale, `mlx_lm.server` serve una richiesta per volta |

I controlli automatici di `quality.py` sono deboli di proposito: fanno emergere il
fallimento grosso. **Il giudizio resta nella lettura degli output integrali**, come per
lo scoring manuale del resto del repo.

## Come si rifa'

```bash
cd cloud-gpu
cp .env.example .env.local && $EDITOR .env.local     # RUNPOD_API_KEY

./pod.sh crea nvfp4     # crea il pod, salva POD_ID in .env.local
./pod.sh attendi        # blocca finche' vLLM non risponde (5-12 min al primo avvio)
./pod.sh log            # se non risponde: dove guardare, e cosa si vede da fuori
./run.sh                # tutti i bench, in ordine
./pod.sh spegni         # TERMINA il pod

./pod.sh crea nvfp4-mtp # secondo giro con lo speculative decoding acceso
./run.sh decode prefill
./pod.sh spegni
```

Varianti: `nvfp4` (riferimento), `nvfp4-mtp` (con la testa MTP in speculative decoding,
3 token di draft), `fp8` (checkpoint ufficiale Qwen, 28 GB di pesi: **richiede una scheda
da 48 GB**, quindi non la PRO 4500).

Sovrascrivibili da ambiente senza toccare gli script: `GPU`, `CLOUD`, `CTX`, `DISCO_GB`, `IMG`.

## Gotcha

- **`spegni` termina, non ferma.** Su RunPod `stop` lascia il container disk, che continua
  a erodere il credito. Con `volumeInGb: 0` non c'e' nulla da conservare.
- **Una variante, un pod.** Cambiare configurazione vuol dire un pod nuovo: sullo stesso
  pod non si distingue piu' quale flag ha prodotto quale numero. Il riscaricamento dei
  pesi costa ~4 minuti, cioe' 2 centesimi.
- **Il primo run e' sempre piu' lento** (cache dei kernel, CUDA graph, allocatore). Tutti
  i bench fanno un warmup e lo scartano: nel bench prefill sul Mac il warmup del 35B
  valeva un fattore 2,3 sulla media.
- **Un 404 dal proxy RunPod non e' un guasto**: vLLM sta ancora caricando i pesi.
- **I log dei pod non sono accessibili da API.** Non c'e' endpoint REST e l'introspection
  GraphQL e' disabilitata sull'Apollo di RunPod: l'unico posto dove si leggono e' la console
  (`https://console.runpod.io/pods/<id>`). `./pod.sh log` stampa il link e diagnostica quel
  che si puo' sapere da fuori, cioe' il codice HTTP del proxy. Se un avvio resta muto oltre
  i 15 minuti il sospetto e' un OOM allocando la KV cache: si riprova con `CTX=131072`.
- **La chiave sta solo in `.env.local`**, coperta da `.gitignore` insieme a `POD_ID`.
  Mai committarla, mai stamparla nei log dei bench.
- **Il saldo e' prepagato e finito.** `./pod.sh stato` lo mostra a ogni chiamata insieme
  ai dollari maturati dal pod acceso.
