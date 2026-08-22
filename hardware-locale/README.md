# hardware-locale - comprare una scheda invece di affittarla

`cloud-gpu/` risponde a "quanto rende spostare Qwen3.8-27B dal portatile a una GPU
affittata a ore". Qui la domanda è la successiva: **esiste una scheda usata che valga
la spesa, invece di pagare 0,69 $/h una RTX 5090?**

Ricerca di mercato e riconciliazione di misure altrui, non un banco di prova. Prezzi
letti su eBay.it il **2026-08-22**, misure di terzi con fonte e data. Nessuna di queste
schede è stata comprata o misurata direttamente.

## Il metodo

Lo stesso di `cloud-gpu/README.md`: il decode di un denso è banda diviso pesi. Su Turing,
Volta e gfx906 non esiste NVFP4, quindi i pesi sono GGUF Q4_K e pesano ~16,8 GB invece
dei 15,6 del checkpoint NVFP4.

La resa misurata sulle Blackwell è 53-55%. Il dato indipendente che la conferma sta in
[sudoingX/qwen38-mtp](https://github.com/sudoingX/qwen38-mtp), tabella comunitaria di
benchmark appaiati baseline → MTP su Qwen3.8-27B, il cui numero 5090 (61,4) coincide con
i 61,3 misurati in `cloud-gpu/results/decode-2026-08-18-1430.csv`.

| GPU | Baseline | Con MTP | n-max |
|---|---|---|---|
| RTX 5090 32GB | 61,4 | 135,0 | 4 |
| RTX 4090 24GB | 47,7 | 76,3 | 2 |
| RTX 3090 24GB | 31,0 | 41,3 | 2 |
| RX 7900 XTX 24GB | 28,8 | 70,7 | 3 |

La 3090 a 31,0 su 936 GB/s dà una resa del 55,6%. È il coefficiente usato per le stime
qui sotto, dove non esiste una misura reale.

## Il prezzo sbarcato

Quasi tutta l'offerta viene dalla Cina, quindi il prezzo dell'inserzione non è il prezzo
pagato. Dazio doganale sulle GPU: **0%** (Information Technology Agreement). Resta l'IVA
al 22% riscossa alla consegna, più 10-15 EUR di gestione doganale del corriere.

    sbarcato = prezzo_inserzione * 1,22 + 12

Le inserzioni dalla Germania sono intra-UE: il prezzo è quello.

## Le schede

| Scheda | Inserzione | Sbarcato | VRAM | Banda | 27B denso Q4 | 35B MoE |
|---|---|---|---|---|---|---|
| **Tesla V100 32GB PCIe** (CN) | 547,91 | **~680** | 32 | 900 | **33-34 misurato** | **99-106 misurato** |
| AMD Instinct MI50 32GB (CN) | 479,48 | ~595 | 32 | 1.024 | 24-30 stimato | non misurato |
| RTX 2080 Ti 22GB modded (DE) | 500 + 17,49 | 517 | 22 | 616 | **30-31 misurato** (con MTP) | non misurato |
| 2x 2080 Ti 22GB + NVLink | 2x 517 | ~1.035 | 44 | 2x616 | **55,3 misurato** | non misurato |
| RTX 3090 (UE) | 1.230 | 1.230 | 24 | 936 | **31,0 misurato** | non misurato |
| Quadro RTX 8000 48GB | ~1.900 | ~1.900 | 48 | 672 | 22 stimato | 34,2 misurato |
| Intel Arc Pro B60 24GB | ~560 | ~560 | 24 | 456 | 15 stimato | non misurato |
| Strix Halo 128GB | ~2.000 | ~2.000 | 128 | 256 | 4-6 misurato | 31-55 misurato |
| RTX 5090 affittata | 0,69 $/h | - | 32 | 1.792 | **61,3 misurato** | - |

### Tesla V100 32GB PCIe, la migliore delle tre

Due fonti indipendenti concordano su un 27B denso Q4:
[hardware-corner](https://www.hardware-corner.net/guides/tesla-v100-32gb-for-llm/) misura
33,94 tok/s a 4K con prefill 814, e
[miyagadget](https://miyagadget.page/en/blog/2026/07/15/tesla-v100-32gb-qwen36-benchmark-en/)
misura 32,9 tok/s a 16K con 23,4 GB di VRAM occupata e 308,6 W di picco. La resa è del
63%, sopra il 53-55% delle Blackwell: l'HBM2 ha latenza migliore della GDDR6X.

Batte la 3090 sul decode del denso senza usare MTP, costa la metà e ha 8 GB in più.

Sul MoE 35B-A3B: 106,35 tok/s (hardware-corner) e 98,8 (miyagadget), con 27 GB occupati
e **206 W**, cioè cento watt meno che sul denso.

Il prezzo scende a ~680 EUR sbarcati contro gli 879-880 delle stesse schede ricondizionate
dentro l'UE (Estonia, Germania), che però arrivano con venditore professionale e reso.

**Costi nascosti:**

- **CUDA 13.0 ha rimosso Volta**, con Maxwell e Pascal. Resti su CUDA 12.x per sempre.
- **I binari precompilati di llama.cpp non includono più sm_70**: va compilato da sorgente
  con `-DCMAKE_CUDA_ARCHITECTURES=70`. Entrambe le fonti sopra hanno dovuto farlo.
- **vLLM 0.20 non compila su sm_70** e TensorRT-LLM ha rimosso la V100 come breaking change.
  Esistono fork: [1CatAI/1Cat-vLLM](https://github.com/1CatAI/1Cat-vLLM) (AWQ 4-bit,
  Qwen3.5 27B/35B validati su V100 multi-GPU) e
  [jajmangold/vllm-sm70](https://github.com/jajmangold/vllm-sm70).
- **Passiva, 300 W, doppio 8-pin**, PSU da 750 W minimo, shroud e ventola aftermarket che
  arrivano a 82 dB. Nessuna uscita video: serve una iGPU per il display.
- **Il prefill è il punto debole**: 814 tok/s contro i 7.732 della 5090. A 128K di contesto
  il decode scende a 16,05.
- **MTP su sm_70 non verificato.** I 33,9 sono senza. Se il percorso `draft-mtp` di
  llama.cpp gira su Volta si arriva a ~45, altrimenti si resta a 34.

### AMD Instinct MI50 32GB, la migliore su carta e la peggiore in pratica

0,58 EUR per GB/s sbarcata, il rapporto migliore della tabella, e 1.024 GB/s di HBM2. La
variante con kit ventola costa 494,89 e va presa: la scheda è passiva e senza shroud va in
throttling.

Il problema è tutto software:

- **gfx906 è fuori dal supporto ROCm.** ROCm 5.7 è l'ultima release pienamente supportata,
  AMD l'ha rimossa dopo la 6.3.3, su ROCm 7.0 gira solo con patch manuale ai tensor file
  ([guida](https://github.com/nullkalahar/mi50-rocm7),
  [thread ROCm #3893](https://github.com/ROCm/ROCm/discussions/3893)).
- **Il MTP degrada pesantemente su Vulkan**
  ([llama.cpp #23774](https://github.com/ggml-org/llama.cpp/issues/23774)). Il MTP è la
  leva che porta la 2080 Ti da 20 a 30 tok/s: senza, si corre al roofline nudo.
- **Crash del backend Vulkan con reasoning disabilitato** su Qwen3.5-35B-A3B
  ([llama.cpp #21608](https://github.com/ggml-org/llama.cpp/issues/21608)). Qui il thinking
  si disabilita sempre, quindi è il percorso che si userebbe.
- Restituzioni non accettate, 55 pezzi in vendita da un solo venditore più altri sei allo
  stesso prezzo: è un flusso di dismissione datacenter, schede che hanno girato 24/7 per
  cinque o sei anni.

Non ho trovato nessuna misura pubblica affidabile su un 27B denso a scheda singola.

Ha senso solo per MoE e contesti lunghi, dove ROCm batte Vulkan e dove la resa scadente
pesa un ottavo perché il lavoro per token è un ottavo.

### RTX 2080 Ti 22GB modded

L'unica misura reale trovata:
[ai-muninn](https://ai-muninn.com/en/blog/qwen38-27b-ud-on-one-2080ti) dà 30-31 tok/s
(31,4 / 30,4 / 31,2 su tre run) con UD-Q4_K_XL da 16,7 GiB, contesto 131.072,
`--spec-type draft-mtp --spec-draft-n-max 2`, VRAM 20.788 su 22.528 MiB. n=3 gli veniva
più lento.

**Un claim circolante di 47,6 tok/s (depth 4, acceptance 0,99, 4,95 token per step) non
regge il confronto**: è il 35% sopra ai-muninn a parità di depth, non dichiara il contesto,
e un'accettazione di 0,99 per token non si vede su lavoro reale. La tabella sudoingX
riporta 0,38-0,95, il checkpoint NVFP4 migliore in `cloud-gpu/` sta a 0,897. Con p=0,99 e
depth 4 la lunghezza attesa accettata è 4,90, quindi i suoi numeri sono internamente
coerenti ma descrivono output altamente prevedibile, non un task agentico.

Realistico: **20-23 tok/s senza MTP, 30-31 con**.

Un'affermazione da correggere: Turing non è tagliata fuori dallo stack moderno come
sembrava. [vLLM-2080Ti-Definitive](https://github.com/weicj/vLLM-2080Ti-Definitive) fa
girare FP8 su sm_75 per la via Marlin, con FlashQLA/FlashInfer, INT8 KV, MTP e CUDAGraph,
su TP=2 con NVLink e 256K di contesto nativo. Bench dichiarato PP64K/TG512: **1.294,3 tok/s
di prefill e 55,3 di decode**, con picchi di 100+ single-request. Il limite è che vive di
un fork mantenuto da una persona sola. Schede miste 11+22 GB non funzionano: TP=2 si
allinea al rank più piccolo.

### Scartate

- **Quadro RTX 8000 48GB** (~1.900): 10,4 tok/s su un 70B denso Q4_K_M, 34,2 su Qwen3
  30B-A3B a 8K. L'autore conclude che due 3090 fanno meglio a meno.
- **Server 4x V100 SXM2 completi** ($1.750-1.995): 128 GB con NVLink a un prezzo ottimo,
  ma è un rack 1U con rumore da officina e 2-3 kW.
- **Strix Halo 128GB** (~2.000): 256 GB/s significano 4-6 tok/s sul denso 27B, peggio del
  MacBook Pro M5. È una macchina da MoE.
- **Moore Threads S4000** (48 GB, 768 GB/s): sotto sanzioni USA dal 2023, introvabile fuori
  dalla Cina.
- **Tesla P100 16GB a $78** e **P40 24GB a $225**: prezzi ridicoli ma Pascal, e sulla P100
  il modello non entra.

## L'economia

Costo per milione di token generati sulla 5090 affittata a 0,69 $/h e 61,3 tok/s:
**3,13 $/M**. Con MTP scende a 1,69.

Una V100 a 680 EUR che fa 33,9 tok/s, con 300 W di scheda più ~100 di sistema a
0,25 EUR/kWh, costa **0,82 EUR/M** di sola corrente. Il risparmio è 2,31 per milione,
quindi la scheda rientra dopo **circa 294 milioni di token generati**, pari a 2.400 ore di
generazione ininterrotta.

Nessuna di queste schede si ripaga con l'inferenza. Si comprano per altro: sempre accesa,
nessun pod da creare, dati che non escono, sperimentazione senza cronometro.

**Variabile che cambia il conto**: serve un desktop x86 dove infilarle. Il lavoro qui gira
su MacBook Pro M5. Se la macchina va costruita, aggiungi 300-500 EUR di mobo, CPU, RAM,
case e PSU da 750 W, e il costo raddoppia.

## Il punto che conta più della scheda

Il denso 27B è il caso peggiore possibile per hardware economico: rilegge 16,8 GB a ogni
token. Un MoE 35B-A3B ne rilegge circa 2.

Sulla stessa V100: 33,9 tok/s sul denso, 99-106 sul MoE, con cento watt in meno. Sulla
stessa 3090 il salto è da 15-25 a 60-120.

La leva non è la scheda, è l'architettura del modello. Un MoE su una V100 da 680 EUR va
il 60% più veloce del denso sulla 5090 affittata. La domanda da chiudere prima di comprare
qualsiasi cosa è se il MoE regge il task booktrack: `qwen36_35b_moe` è già nel giro di test.

## Un gotcha che vale indipendentemente dall'hardware

Se il chat template rende la history in modo diverso tra un turno e l'altro, il prefisso
cambia e il KV cache non si riusa. Un caso documentato: 163 secondi di re-prefill a ogni
turno su una conversazione da 64K, risolti sostituendo il template, con hit rate risalito
al 94,5%.

Qui il prefill a 210.000 token arriva a 94,3 secondi (`cloud-gpu/README.md:158`). Se un
template instabile invalida il prefix cache tra i turni dell'orchestratore, quel prefill si
paga a ogni giro invece che una volta sola. Da verificare a prescindere dalla scheda.

## Cosa resta da verificare

1. Se `draft-mtp` di llama.cpp gira su sm_70 (V100). Cambia il decode da 34 a ~45.
2. Se il MoE 35B-A3B regge il task booktrack alla qualità del denso 27B.
3. Se il prefix cache dell'orchestratore si sta invalidando fra i turni.
4. Se esiste un desktop x86 dove infilare la scheda, o va costruito.
