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

| GPU | VRAM | Arch | Banda | NVFP4 nativo | community | secure | Tetto teorico | Misurato |
|---|---|---|---|---|---|---|---|---|
| **RTX 5090** | 32 GB | SM120 | **1792 GB/s** | si | **0,69** | 0,99 | ~115 tok/s | **61,3** |
| RTX PRO 4500 Blackwell | 32 GB | SM120 | 896 GB/s | si | non allocabile | 0,72 | ~57 tok/s | - |
| RTX PRO 5000 Blackwell | 48 GB | SM120 | 1344 GB/s | si | 0,82 | 0,96 | ~86 tok/s | **47,2** |
| RTX 6000 Ada | 48 GB | SM89 | 960 GB/s | **no**, ricade su Marlin | 0,74 | 0,84 | ~34 tok/s in FP8 | - |
| L40S | 48 GB | SM89 | 864 GB/s | **no** | 0,79 | 0,99 | ~31 tok/s in FP8 | - |
| RTX PRO 6000 Blackwell | 96 GB | SM120 | 1792 GB/s | si | 1,69 | 2,09 | ~115 tok/s | - |

Il tetto teorico e' banda diviso pesi, e la resa reale sta al 53-55% su entrambe le
schede misurate: 61,3 su 115 e 47,2 su 86. E' la resa di un denso, non un difetto.

Tutto cio' che e' **Ada esce due volte**: meta' banda e NVFP4 senza kernel nativi, che
ricade sul percorso Marlin. Sotto il dollaro restano solo schede Blackwell.

Scelta: **dipende dal contesto che serve**, e sono state misurate entrambe.

| | RTX 5090, 0,69 $/h | RTX PRO 5000, 0,82 $/h |
|---|---|---|
| decode | 61,3 tok/s | 47,2 |
| prefill | 7.732 tok/s | 5.453 |
| contesto usabile | 65.536 | **262.144** |
| sessioni sotto 2 s di TTFT | 16 | **32** |

La 5090 e' il 30% piu' veloce e costa un terzo in meno per milione di token. La PRO 5000
ha 48 GB, e quella memoria compra quattro volte il contesto e il doppio della concorrenza
utilizzabile. Il rapporto di decode misurato (0,77) coincide con il rapporto di banda
(0,75): per un modello denso il decode e' banda di memoria e nient'altro.

Si sceglie con `GPU="NVIDIA RTX PRO 5000 Blackwell" CTX=262144 ./pod.sh crea nvfp4`.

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
| `thinking.py` | Cosa costa il ragionamento e cosa arriva al client mentre pensa. Isola l'effetto di `reasoning_effort` | - |
| `equivalenza.py` | Confronta gli output byte a byte fra due pod, per sapere se cambiare configurazione cambia il risultato | verifica lasciata aperta in `throughput/MTP-2026-08-17.md` |

I controlli automatici di `quality.py` sono deboli di proposito: fanno emergere il
fallimento grosso. **Il giudizio resta nella lettura degli output integrali**, come per
lo scoring manuale del resto del repo.

## pi contro il pod

I bench in `bench/` parlano con vLLM in diretta. Per far girare il task booktrack sul
modello del pod serve invece l'agent, e `./pod.sh attendi` gli prepara la configurazione
da sé: legge id del modello e contesto effettivo da `/v1/models` e scrive
`pi-profilo/models.json`. L'id lo dichiara il server perché è l'unico che lo sa davvero,
e un id sbagliato produce un 404 che sembra un problema di rete.

```bash
eval "$(./pod.sh url)"     # VLLM_URL + PI_CODING_AGENT_DIR + PI_OFFLINE
pi --list-models           # deve elencare solo vllm-pod: se ne vedi altri, la dir è sbagliata
pi -p --provider vllm-pod --model "Inferact/Qwen3.8-27B-NVFP4" "..."
```

`PI_CODING_AGENT_DIR` tiene pi lontano da `~/.pi/agent`: nel profilo non ci sono estensioni,
skill né settings personali, quindi l'harness della misura è un file di questo repo invece
dello stato del laptop. È la stessa ragione per cui `scripts/run-local-*.sh` passa
`--no-extensions --no-skills --no-prompt-templates --no-context-files`.

Il sampling è fissato ai valori raccomandati dalla model card, uno per modalità
(no-thinking: `temperature 0.7`, `top_p 0.80`, `top_k 20`, `presence_penalty 1.5`). Senza
fissarlo si eredita il default del server, che su vLLM non è quello di LM Studio: il
confronto M5 contro GPU misurerebbe due configurazioni invece di due macchine.

Il profilo generato non si versiona, contiene il POD_ID e vive quanto il pod. Quando lanci
una run, copialo nella sandbox accanto a `SPEC-snapshot.md`: senza, fra un mese non sai più
con quale temperatura è stato prodotto quel codice.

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

Sovrascrivibili da ambiente senza toccare gli script: `GPU`, `CLOUD`, `CTX`, `DISCO_GB`, `IMG`, `THINKING`.

## Risultati

`results/RISULTATI-2026-08-18.md` e' la lettura; i CSV e i markdown accanto sono i dati
grezzi, un file per giro, mai sovrascritti.

In sintesi, contro M5 32 GB sullo stesso modello a 4 bit:

- **RTX 5090**: decode 61,3 tok/s (7,7x), 113,4 con MTP (14,2x), prefill 7.732 (36,1x).
- **RTX PRO 5000**: decode 47,2 (5,9x), prefill 5.453 (25,5x), ma 262.144 di contesto e
  32 sessioni concorrenti sotto i 2 secondi di primo token invece di 16.

Il decode perde l'8,7% passando da 4.800 a 210.000 token di contesto: l'attention ibrida
tiene. Il costo vero del contesto lungo e' il primo token, che a 210.000 arriva a 94,3
secondi.

## Gli stessi bench contro un gateway

I bench parlano OpenAI-compatibile e non sanno dove gira il modello: con una chiave e un
id espliciti misurano OpenRouter o Vercel come misurano il pod.

```bash
export VLLM_URL="https://openrouter.ai/api/v1" LLM_API_KEY="$OPENROUTER_API_KEY"
export LLM_MODEL="qwen/qwen3.8-27b"
cd bench && uv run decode.py --runs 10
```

`LLM_MODEL` serve perche' un gateway elenca centinaia di modelli su `/v1/models` e il
primo non e' il nostro; il pod ne serve uno solo e lo dichiara.

Il confronto, in una riga: **OpenRouter costa ~0,008 $ per task e lascia controllare il
ragionamento, il pod costa 0,042 $ a sessione singola ma 0,12 $/1M token in saturazione.**
Il dettaglio e i numeri sono in `results/RISULTATI-2026-08-18.md`.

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
- **L'endpoint del pod è pubblico.** `https://<id>-8000.proxy.runpod.net` non chiede
  autenticazione e vLLM parte senza `--api-key`: chi conosce il POD_ID usa la tua GPU a
  tue spese. Per un pod che vive due ore è un rischio accettato, non un rischio assente.
- **La modalità thinking deve combaciare con le run locali.** Il pod parte con
  `--reasoning-parser qwen3`, quindi il thinking è acceso di suo; il profilo pi lo spegne
  dal chat template, come le run su MLX fanno con `--chat-template-args`. Per l'altra
  modalità: `THINKING=thinking ./pod.sh attendi`.
- **Il saldo e' prepagato e finito.** `./pod.sh stato` lo mostra a ogni chiamata insieme
  ai dollari maturati dal pod acceso.
- **Il ragionamento vuole `reasoning_effort` esplicito.** Col default Qwen3.8-27B non
  converge sui task brevi: supera i 32.000 token senza produrre risposta e il proxy
  chiude in HTTP 524. Con `low` o `medium` chiude in ~3.000 token.
- **Un pod puo' morire per colpa dell'host.** `CUDA unknown error` due secondi dopo
  l'avvio, senza che la configurazione sia cambiata: e' il community cloud, si ricrea il
  pod e se ne prende un altro.
- **Il contesto entra o non entra a seconda della scheda.** Su 32 GB il tetto reale e'
  ~112.000 token contro i 262.144 dichiarati dal model card; su 48 GB i 262.144 partono
  davvero. Il numero da guardare non e' il model card, e' `gpu_worker.py` nel log, che
  stampa quanta KV cache resta dopo pesi, attivazioni e CUDA graph.
- **Il thinking di Qwen3.8-27B non si spegne sui gateway.** Su OpenRouter
  `chat_template_kwargs` viene ignorato e funziona solo `reasoning_effort`; su Vercel non
  funziona niente, nemmeno `reasoning.effort: "none"`. Solo sul pod `enable_thinking:
  false` ha effetto. Senza controllo il modello non converge sui task brevi.
- **La shell qui e' zsh, non bash.** Una stringa di flag in variabile non si spezza in
  argomenti (`uv run quality.py $cfg` passa un argomento solo), e il bench non fallisce:
  prosegue coi default. Si usano argomenti espliciti o un array.
