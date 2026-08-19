# Qwen3.8-27B su GPU affittata, 2026-08-18

Stesso modello che `throughput/` misura su MacBook Pro M5 32 GB, servito da vLLM 0.27.1
su GPU noleggiate su RunPod. Stessi prompt, stesse metriche. Due schede misurate:
**RTX 5090 32 GB a 0,69 $/h** e **RTX PRO 5000 Blackwell 48 GB a 0,82 $/h**.

Salvo dove indicato, i numeri nel testo sono quelli della 5090. Il confronto fra le due
schede sta in fondo, nella sezione "Trentadue giga contro quarantotto".

Checkpoint `Inferact/Qwen3.8-27B-NVFP4`, tensor parallel 1, contesto 65.536,
KV cache in fp8, kernel `FlashInferCutlassNvFp4LinearKernel` su sm120 (NVFP4 nativo,
non il fallback Marlin), attention FlashInfer. Nessuno speculative decoding.

## Il confronto con il portatile

| | RTX 5090, 0,69 $/h | M5 32 GB | rapporto |
|---|---|---|---|
| **decode**, stream singolo, 400 token | **61,3 tok/s** (spread 0%) | 8,0 | **7,7x** |
| **prefill**, prompt da 6.724 token | **7.732 tok/s** (spread 6%) | 214 | **36,1x** |

La forbice fra i due rapporti e' il risultato principale. **Affittare una GPU compra
soprattutto la lettura del prompt, non la generazione.** Il decode e' limitato dalla
banda di memoria e la 5090 ne ha 1792 GB/s contro i ~400 effettivi del M5; il prefill
e' limitato dal calcolo, e li' il divario fra le due macchine e' molto piu' largo.

Per un coding agent, che rilegge file lunghi a ogni turno, conta piu' il secondo numero.

I 61,3 tok/s sono il **53% del tetto teorico** (1792 GB/s diviso 15,6 GB di pesi NVFP4
fa ~115 tok/s). Non e' un difetto di configurazione: i kernel NVFP4 nativi sono attivi,
verificato nel log di avvio. E' la resa reale di un denso su questa scheda.

## Costo per milione di token

| Regime | tok/s aggregati | $/1M token |
|---|---|---|
| stream singolo | 61,3 | **3,13** |
| 16 sessioni concorrenti | 806 | **0,24** |
| 32 sessioni concorrenti | 1.616 | **0,12** |

Il costo per token dipende dal riempimento della macchina molto piu' che dalla scheda:
fra una sessione e trentadue ci sono 26 volte.

## Rampa di concorrenza

| Sessioni | decode per sessione | aggregato | TTFT medio | TTFT p95 |
|---|---|---|---|---|
| 1 | 61,2 | 61 | 0,20 s | 0,20 s |
| 2 | 54,8 | 110 | 0,35 s | 0,36 s |
| 4 | 53,5 | 214 | 0,40 s | 0,43 s |
| 8 | 55,1 | 441 | 0,44 s | 0,46 s |
| 16 | 50,4 | 806 | 0,60 s | 0,75 s |
| 32 | 50,5 | 1.616 | **2,38 s** | 4,78 s |

**A limitare e' il primo token, non il throughput.** L'aggregato continua a salire fino
in fondo e la macchina non satura mai; quello che si degrada e' l'attesa percepita, che
fra 16 e 32 sessioni fa un salto di quattro volte. La capacita' utilizzabile e' quella
entro cui il TTFT resta sotto i 2 secondi: **16 sessioni**.

Questa e' l'unica misura che il portatile non puo' dare: `mlx_lm.server` serve una
richiesta per volta, quindi il batching continuo e' cio' che si compra affittando.

## Contesto lungo

| Token di contesto | prefill tok/s | decode tok/s | TTFT | l'ago |
|---|---|---|---|---|
| 4.823 | 6.724 | 61,1 | 0,72 s | trovato |
| 17.358 | 7.412 | 60,3 | 2,34 s | trovato |
| 34.587 | 6.480 | 59,4 | 5,34 s | trovato |
| 53.670 | 5.759 | 58,5 | 9,32 s | trovato |

**Il decode perde il 4,3% passando da 4.800 a 53.700 token di contesto.** E' la conferma
diretta dell'ipotesi lasciata aperta in `throughput/PREFILL-2026-08-17.md`: l'attention
ibrida tiene la KV cache piccola al crescere del contesto. Il log di vLLM lo dice in
chiaro (`Setting attention block size to 1568 tokens to ensure that attention page size
is >= mamba page size`): i layer Gated DeltaNet sono pagine mamba, non KV.

L'ago era un fatto inventato piantato a meta' prompt, ed e' stato ritrovato a tutte le
lunghezze: la finestra e' usata, non solo allocata.

Il TTFT cresce invece linearmente e diventa la variabile che si sente: **9,3 secondi**
prima del primo carattere su un contesto da 53.700 token.

## Tool calling

Cinque prove su cinque: chiamata singola, argomenti JSON validi, uso del risultato del
tool nella risposta, due chiamate nello stesso turno, e nessuna chiamata quando la
domanda non ne richiede. Parser `qwen3_coder` con `--enable-auto-tool-choice`.

Vale la pena ripetere perche' questo bench gira per primo: **col parser sbagliato vLLM
non da' errore.** Restituisce HTTP 200, `tool_calls: null` e il markup della chiamata
dentro `content`. L'agente riceve una risposta valida e vuota e smette di usare gli
strumenti, senza una riga di log.

## Capienza: tre numeri diversi, da non confondere

| | token | che cosa e' |
|---|---|---|
| **53.670** | **misurato** | il contesto piu' lungo su cui il banco ha girato, con l'ago ritrovato |
| 65.536 | configurato | il `--max-model-len` imposto qui, cioe' il tetto per singola richiesta |
| ~112.000 | calcolato | quanto reggerebbe la KV cache allocata. Mai verificato, perche' il `max-model-len` di questo pod lo impedisce |
| 262.144 | dichiarato | il contesto nativo del model card. Su questa scheda non entra |

Il primo numero e' un fatto, il terzo e' aritmetica: 3,57 GiB di KV a ~32 KB ogni 1.000
token. Il quarto e' smentito, e i tentativi falliti dicono perche':

| | GiB |
|---|---|
| VRAM della scheda | 31,36 |
| budget a `gpu-memory-utilization 0.96` | 30,11 |
| pesi NVFP4 e memoria non-torch | 23,48 |
| picco di attivazione | 3,05 |
| CUDA graph | 0,80 |
| **resta per la KV cache** | **3,57** |

A ~32 KB ogni 1.000 token, 3,57 GiB reggono **~112.000 token**. A `gpu-memory-utilization`
di default (0,90) vLLM stimava il tetto a **70.560**, numero che stampa lui stesso
nell'errore. Il banco gira a 65.536 per avere margine.

Due tentativi sono serviti a scoprirlo, ed entrambi i modi di fallire sono istruttivi:
a 262.144 il crash e' un `torch.OutOfMemoryError` dentro `profile_cudagraph_memory`,
a 131.072 e' un `ValueError` esplicito che dichiara il tetto stimato.

## Note di configurazione che cambiano il risultato

- **`--limit-mm-per-prompt '{"image":0,"video":0}'`**: Qwen3.8-27B e' un modello
  vision-language e vLLM riserva una encoder cache da 16.384 token anche se non gli si
  mandera' mai un'immagine. Su 32 GB quella riserva decide se il server parte.
- **`enable_prefix_caching=False` e' della configurazione, non del modello.** vLLM lo
  disabilita da se' su questo pod (hit rate 0,0% in ogni riga di log) e la spiegazione
  plausibile era l'attention ibrida, che rende lo stato dei layer Gated DeltaNet non
  ricostruibile per prefisso. Plausibile e sbagliata: il 2026-08-19 il provider Chutes,
  via OpenRouter, ha servito **6.272 token su 6.299 da cache** alla seconda chiamata con
  prefisso identico, portando il costo da 0,0027 a 0,00042 dollari. Quindi il caching su
  questo modello si puo' fare, e quello che manca qui e' la configurazione del pod, non
  una possibilita' dell'architettura.
- **`--kv-cache-dtype fp8` non e' calibrato su questo checkpoint.** vLLM avverte:
  `Using uncalibrated q_scale 1.0 and/or prob_scale 1.0 with fp8 attention. This may
  cause accuracy issues.` Fa risparmiare memoria, ma la qualita' non e' stata verificata
  contro `auto`. E' la verifica aperta piu' importante di questo banco.
- **La testa MTP e' inclusa nel checkpoint NVFP4** (15 tensori `mtp.*` su 2.111), mentre
  i checkpoint MLX per Mac la omettono e vanno fusi a mano
  (`throughput/MTP-2026-08-17.md`). Stesso modello, due distribuzioni diverse.

## Speculative decoding: la testa MTP

Secondo pod, stessa scheda, `--speculative-config '{"method":"mtp","num_speculative_tokens":3}'`.
La testa MTP e' dentro il checkpoint NVFP4 (15 tensori `mtp.*` su 2.111), quindi non
serve fondere niente: vLLM risolve l'architettura come `Qwen3_5MTP` e parte.

| | senza speculative | con MTP | rapporto |
|---|---|---|---|
| RTX 5090, 0,69 $/h | 61,3 tok/s | **113,4 tok/s** | **1,85x** |
| M5 32 GB (`throughput/MTP-2026-08-17.md`) | 8,03 | 11,75 | 1,55x |
| rapporto contro il Mac | 7,7x | **14,2x** | |

**113,4 tok/s e' praticamente il tetto teorico della banda** (115). Lo speculative e'
esattamente cio' che permette di arrivarci: produce piu' token per ogni rilettura dei
pesi, e per un modello denso quella rilettura e' il vincolo.

L'1,85x e' sotto il 2,5-3x che l'accettazione dichiarata (0,897) farebbe sperare, e vLLM
dice perche' all'avvio: `Enabling num_speculative_tokens > 1 will run multiple times of
forward on same MTP layer, which may result in lower acceptance rate`. C'e' **un solo
layer MTP**, riusato tre volte in cascata: il drafter predice a partire dalle proprie
predizioni e l'accettazione degrada a ogni passo.

Per confronto, SGLang dichiara 206,1 tok/s sulla stessa scheda con DSpark, che usa un
drafter separato e una finestra di verifica da 8 token invece di 4. Il rapporto
206/113 = 1,82 e' coerente con quel raddoppio di finestra. Non verificato qui.

### Il prefill non e' confrontabile fra i due pod

Con lo speculative attivo vLLM abbassa `max_num_scheduled_tokens` a 2048 e lo dichiara
(`This may lead to suboptimal performance`). Misurare il prefill sul pod MTP e metterlo
in tabella accanto ai 7.732 tok/s dell'altro sarebbe confrontare due configurazioni
diverse spacciandole per una: non e' stato fatto.

### Gli output non sono identici, ma la causa non e' isolata

A `temperature 0` e seed fisso, su quattro prompt, il pod MTP e quello base divergono su
tre. Il controllo che rende il dato interpretabile: **il server e' perfettamente
deterministico con se stesso** (4/4 identici rilanciando sullo stesso pod), quindi la
divergenza e' della configurazione, non rumore.

Attenzione pero': i due pod differiscono per **due** cose, non una. Oltre all'MTP, il
`max-model-len` e' 65.536 contro 32.768, e quello cambia la dimensione dei blocchi di
attenzione e con essa l'aritmetica in virgola mobile. A temperatura 0 una differenza
infinitesima ribalta l'argmax quando due candidati sono vicini, ed e' coerente col fatto
che le divergenze cominciano a meta' risposta e non all'inizio. **La divergenza non e'
attribuibile al solo speculative decoding.**

Le differenze osservate sono riformulazioni, non errori (`l'unita' di elaborazione
grafica` contro `il processore grafico`). L'unico prompt identico e' l'elenco dei primi
dodici numeri primi, dove non esistono candidati ambigui.

Il fatto pratico che resta: **due pod con configurazione di serving diversa non danno
gli stessi output nemmeno a temperatura 0 con seed fisso.**

## Il ragionamento: va acceso, ma con `reasoning_effort` esplicito

E' il risultato meno atteso di questo banco.

Con `enable_thinking: true` e **nessun** `reasoning_effort`, su due task su cinque il
modello non converge: supera i 32.000 token di ragionamento senza produrre una riga di
risposta. Su `codice-breve`, che chiede una funzione Python di venti righe, produce
102.134 caratteri di ragionamento e si ferma solo perche' finisce il budget.

Isolando la variabile sullo stesso prompt:

| `reasoning_effort` | finish | token | ragionamento | contenuto | tempo |
|---|---|---|---|---|---|
| default | **HTTP 524**, timeout del proxy | non converge | | | >100 s |
| `low` | `stop` | 3.020 | 2.918 char | **7.061 char** | 27 s |
| `medium` | `stop` | 2.705 | 2.262 char | 6.761 char | 24 s |
| `xhigh` | **HTTP 524**, timeout del proxy | non converge | | | >100 s |

**Il default si comporta come `xhigh`.** Con `low` o `medium` il modello chiude e produce
una risposta piu' lunga di quella in modalita' veloce.

Rifatto il confronto sui cinque task, con seed fissato e controlli corretti:

| task | veloce | `low` | `medium` |
|---|---|---|---|
| codice-breve | 3/3 | 3/3 | 3/3 |
| backend-spec su SPEC | 7/7 | 7/7 | 7/7 |
| ragionamento-costi | 2/2 | 2/2 | 2/2 |
| **lettura-codice** | **2/3** | **3/3** | **3/3** |
| italiano-tecnico | 4/4 | 4/4 | 4/4 |
| **totale** | **18/19** | **19/19** | **19/19** |
| token generati | 3.841 | 17.303 | 19.452 |
| caratteri di ragionamento | 0 | 36.563 | 43.995 |

**Il ragionamento vince di un punto su diciannove e costa 4,5 volte i token.** La
differenza e' tutta su `lettura-codice`, dove la modalita' veloce liquida tre domande in
256 token e non arriva a dire che gli script misurano token al secondo.

`low` e `medium` danno lo stesso punteggio; `low` spende l'11% di token in meno. Fra i
due non c'e' motivo di preferire `medium` su questi task.

### Quanto vale davvero questo confronto

Poco piu' di un'indicazione, e le ragioni vanno dette tutte.

**Il seed va fissato o il bench misura anche il proprio rumore.** I primi giri sono stati
eseguiti senza `seed` esplicito, e vLLM non e' riproducibile fra richieste nemmeno a
temperatura 0: lo stesso task, stessa configurazione, ha dato 2/3 e poi 3/3 in due
esecuzioni consecutive, con 2.516 e 1.901 token. Con `seed = 42` in `bench/common.py`
tre esecuzioni consecutive danno numeri identici al carattere, ed e' stato verificato.

Resta che i numeri sopra sono **N=1 per cella su cinque task**, e la differenza fra
veloce e ragionante e' un punto solo, su un solo task. E' un'indicazione riproducibile,
non una misura di capacita'.

**Due controlli automatici su cinque erano difettosi**, e li ho trovati solo leggendo
gli output:

- `c_aritmetica` cercava il numero 8.235 con una regex che non tollerava lo spazio fra
  le migliaia. Il modello aveva scritto `8 235 ore`, che e' la forma corretta in
  italiano, e il controllo leggeva un `8` e un `235`, dichiarando sbagliata una risposta
  giusta.
- `c_lettura_codice` pretendeva che l'output nominasse i tre modelli o il confronto
  denso/MoE, che il prompt **non chiede**: penalizzava il modello per non aver risposto
  a una domanda che non gli era stata fatta. Sostituito con un controllo per ciascuna
  delle tre domande poste.

E' il terzo e quarto caso in questo repo di controllo automatico che sottostima, dopo i
due dichiarati in `README.md`. La regola operativa che ne esce: **un controllo si scrive
guardando il prompt, non guardando cosa ci si aspetta di leggere, e il punteggio
automatico non si cita senza aver letto gli output.** Gli output integrali di ogni giro
sono in `results/quality-*.md`.

**Un troncamento non e' un fallimento.** Nella prima versione del bench le risposte con
`finish_reason=length` venivano contate zero, ed e' cosi' che ne era uscita la
conclusione, sbagliata, che il ragionamento non serve. Ora sono marcate ed escluse dal
punteggio.

## Trentadue giga contro quarantotto

La 5090 e la PRO 5000 Blackwell sono entrambe Blackwell con NVFP4 nativo e differiscono
per due cose: la banda di memoria (1792 contro 1344 GB/s) e la VRAM (32 contro 48 GB).
Misurate sugli stessi bench, con lo stesso checkpoint.

| | RTX 5090, 0,69 $/h | RTX PRO 5000, 0,82 $/h |
|---|---|---|
| decode | 61,3 tok/s | **47,2** (0,77x) |
| prefill | 7.732 tok/s | **5.453** (0,71x) |
| contesto configurabile | 65.536 (tetto reale ~112k) | **262.144 pieni** |
| contesto misurato con l'ago | 53.670 token | **210.179 token** |
| concorrenza sotto 2 s di TTFT | 16 sessioni | **32 sessioni** |
| TTFT a 32 sessioni | 2,38 s | **0,87 s** |
| aggregato a 32 sessioni | **1.616 tok/s** | 1.086 tok/s |
| costo per 1M token, stream singolo | **3,13 $** | 4,83 $ |

### Il decode e' memory-bound, verificato

Il rapporto di decode misurato e' 47,2 / 61,3 = **0,77**, contro il rapporto di banda
1344 / 1792 = **0,75**. Due punti percentuali di scarto su una previsione fatta prima
della misura: per un modello denso il decode e' banda di memoria e nient'altro.

Il prefill invece sta a **0,71**, fra il rapporto di banda (0,75) e quello dei CUDA core
(14.080 / 21.760 = 0,65). Coerente con una fase compute-bound che usa anche la memoria.

### La memoria in piu' non serve solo al contesto

Il risultato meno atteso e' sulla concorrenza. **A 32 sessioni la PRO 5000 tiene 0,87 s
di primo token contro i 2,38 della 5090**, cioe' resta dentro la soglia di usabilita'
dove l'altra ne esce. Ha cinque volte la KV cache, quindi non deve mettere richieste in
coda mentre l'altra fa preemption.

La 5090 ha aggregato piu' alto (1.616 contro 1.086 tok/s) e costo per token piu' basso,
ma quel throughput e' fuori dalla soglia di attesa accettabile: **e' capacita' che non si
puo' usare.**

### Il contesto lungo, misurato fino in fondo

Su 48 GB i 262.144 nativi partono davvero: nessun tetto inferiore nascosto, e i 250.000
del bench sono stati rifiutati solo perche' prompt piu' output sforavano il limite
nominale.

| Token di contesto | prefill tok/s | decode tok/s | TTFT | l'ago |
|---|---|---|---|---|
| 4.823 | 5.576 | 47,2 | 0,87 s | trovato |
| 17.420 | 5.782 | 48,7 | 3,01 s | trovato |
| 67.748 | 4.302 | 47,3 | 15,7 s | trovato |
| 134.874 | 3.022 | 45,7 | 44,6 s | trovato |
| 210.179 | 2.229 | 43,1 | **94,3 s** | trovato |

**Il decode perde l'8,7% su un fattore 44 di contesto.** Sulla 5090 si vedeva il 4,3% su
un fattore 11: il calo cresce molto meno che linearmente, ed e' la conferma piu' solida
dell'attention ibrida che questo banco produce.

Il limite vero e' un altro ed e' l'ultima colonna: **94,3 secondi per leggere 210.179
token.** Un agente che riempie la finestra aspetta un minuto e mezzo prima del primo
carattere, e nessuna delle due schede lo evita. Il prefill scende da 5.576 a 2.229 tok/s
al crescere del contesto, quindi il costo di lettura non e' nemmeno lineare.

### Quale scegliere

**5090** se il contesto sta in 65k e conta il costo per token: e' il 30% piu' veloce e
costa un terzo in meno per milione di token.

**PRO 5000** se serve il contesto lungo o piu' di sedici sessioni insieme: tredici
centesimi l'ora in piu' comprano quattro volte il contesto e il doppio della concorrenza
utilizzabile, al prezzo del 23% di velocita'.

## Perimetro

Una scheda, un checkpoint, un motore, un livello di quantizzazione. Tre ripetizioni per
i punti di throughput, **una sola per ogni cella di qualita'**. Prompt corti in decode,
un solo prompt lungo in prefill, cinque task nel repertorio di qualita'.

Nessuna verifica della qualita' dell'output contro il modello a piena precisione, quindi
**niente di quanto sopra dice che NVFP4 e KV cache fp8 conservino l'accuratezza**: dicono
quanto vanno, non quanto valgono. Con `--kv-cache-dtype fp8` vLLM avverte esplicitamente
che i fattori di scala non sono calibrati su questo checkpoint, ed e' la verifica aperta
piu' importante che questo banco lascia.

I prezzi di 0,69 e 0,82 $/h sono quelli del community cloud RunPod nel momento della
misura, su host non identificati e diversi fra un pod e l'altro.

Le due schede sono state misurate con `max-model-len` diverso (65.536 e 262.144), perche'
su 32 GB il contesto pieno non entra. E' una differenza di configurazione oltre a quella
di hardware, e sui numeri di decode e prefill a contesto corto non dovrebbe pesare, ma
non e' stato verificato tenendo il contesto uguale. Su quegli host si e' visto anche
il rovescio: un pod e' morto con `CUDA unknown error` due secondi dopo l'avvio, senza
che la configurazione fosse cambiata, ed e' bastato ricrearlo per prenderne uno sano.

### Come e' stato costruito questo banco

Sei tentativi di pod prima di uno che partisse, e ognuno ha lasciato un fatto:

| tentativo | esito | cosa ha insegnato |
|---|---|---|
| 1 | terminato subito | `cloudType: SECURE` costa il doppio: verificare sempre `costPerHr` dopo la creazione |
| 2 | crash loop invisibile | l'API RunPod non espone i log dei pod: il container se li serve da solo su 8001 |
| 3 | OOM a 262.144 di contesto | i 24,18 GiB di pesi non lasciano spazio alla KV cache a contesto pieno |
| 4 | `ValueError` a 131.072 | vLLM dichiara il tetto stimato nell'errore: 70.560 token a `gpu-memory-utilization` di default |
| 5 | `CUDA unknown error` | host community rotto, non un problema di configurazione |
| 6 | in servizio | |

Costo complessivo dei tentativi falliti: circa 0,25 dollari.

## Poi: gli stessi bench contro i gateway, 2026-08-19

I bench parlano OpenAI-compatibile, quindi con una chiave e un `LLM_MODEL` misurano un
gateway esattamente come misurano il pod. E' il confronto che dice cosa si compra
affittando una GPU invece di pagare a token.

### Il controllo del ragionamento decide tutto

Qwen3.8-27B con il thinking al livello di default **non converge** sui task di codifica:
brucia il budget in ragionamento e non produce risposta. Il controllo esiste, ma non
ovunque.

| endpoint | come si controlla | esito su `codice-breve` |
|---|---|---|
| pod vLLM | `reasoning_effort` **e** `enable_thinking: false` | 3.020 token, `stop` |
| OpenRouter | `reasoning_effort` (`chat_template_kwargs` **ignorato**) | 1.957 token, `stop` |
| Vercel AI Gateway | **niente**, nemmeno `reasoning.effort: none` | 13.942 token |

Su OpenRouter `reasoning_effort` funziona su **tutti e quattro** i provider: Venice,
Chutes, AkashML e Io Net hanno chiuso il task con `stop`, fra 2.336 e 2.912 token e
1.878-2.678 caratteri di ragionamento. Non e' una peculiarita' di un fornitore.

Su Vercel nessuna delle sintassi documentate ha effetto, e `reasoning_options` per questo
modello e' `null`: la doc mappa `reasoning` esplicitamente solo su OpenAI, Anthropic,
Google, Groq e SpaceXAI, e per gli altri dichiara *"generic mapping applied"*.

### Vercel: veloce, instabile, senza risposta una volta su due

Decode su dieci run: **mediana 72,6 tok/s**, quindi sopra i 61,3 del pod, ma minimo 20,4
e massimo 104,7, **spread 127%**. Sul pod lo stesso bench dava spread 0%.

Sulle richieste con ragionamento esteso, **quattro `finish_reason: error` su sette**, con
lo stream che cade a meta' senza restituire nulla e senza `usage`. E non c'e' una soglia:
un run e' arrivato a 61.040 caratteri con successo, altri si sono rotti a 49.207 e 57.833.
Uno si e' interrotto sulla frase `Let's craft final answer elegantly:`, cioe' un istante
prima di rispondere.

La risposta di Vercel inoltre **non dichiara quale provider ha servito**, mentre
OpenRouter lo mette nel campo `provider`. Per un banco che confronta run, e' la
differenza fra un dato attribuibile e uno no.

### Il prompt caching esiste, ma dipende dal fornitore

| provider | input | output | cache read |
|---|---|---|---|
| Chutes | **0,40** | **3,00** | **0,04** |
| Venice | 0,45 | 3,20 | **nessuna** |
| AkashML | 0,45 | 3,20 | 0,05 (bf16, non quantizzato) |
| Io Net | 0,44 | 3,15 | 0,25 |

Misurato su Chutes con prefisso identico: **6.272 token su 6.299 da cache** alla seconda
chiamata, costo da 0,0027 a 0,00042 dollari, cioe' **6,3 volte meno**.

La cache e' del singolo fornitore: se il routing devia, si azzera. Con
`allow_fallbacks: false` il routing resta dentro la lista dichiarata, ma dentro quella
lista puo' comunque cambiare, e va registrato chi ha risposto.

### Cosa conviene, alla fine

| | costo per task | quando conviene |
|---|---|---|
| OpenRouter, Chutes primo | ~0,008 $ | quasi sempre: controllo pieno, cache, fornitore dichiarato |
| pod proprio | 0,042 $ a sessione singola, **0,12 $/1M token a 32 sessioni** | batch saturante, contesto oltre i provider, controllo di quantizzazione e MTP |
| Vercel | ~0,005 $ | carichi tutti input dove la latenza non conta, e non per questo modello |

Il pod resta l'unico posto dove decidi quantizzazione, KV cache, speculative decoding e
contesto. Il resto del tempo, un gateway con `reasoning_effort` costa un ordine di
grandezza meno.
