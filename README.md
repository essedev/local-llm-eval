# local-llm-eval

Esperimenti sul **coding agentico locale su MacBook Pro M5 32 GB**, con confronto contro modelli cloud via OpenRouter. Quattro round di test storici (19/05 → 26/05 2026, archiviati) più un round 5 con metodologia ripulita, avviato e fermo allo smoke run. Ad agosto 2026 il repo si è allargato alla velocità: throughput sul portatile, Qwen3.8-27B su GPU affittata, costo di una scheda usata. Task standard: `booktrack`, FastAPI + SQLite backend, React + Vite frontend, CRUD libri con status.

Setup, log turn-per-turn, codice generato, scoring manuale e dati di costo per ogni run sono nel repo.

**Il setup misurato qui è configurato da [llm-dash](https://github.com/essedev/llm-dash)**: profili modello, `mlx_lm.server`, gestione della memoria unificata.

## Cosa misura, e cosa no

I numeri di questo repo descrivono **una cosa sola**: quanto bene un modello genera un'app CRUD da ~150 righe, in un harness agentico minimale, a quantizzazione 4-bit. Dentro quel perimetro le misure sono ripetibili e i dati grezzi sono qui.

Fuori da quel perimetro non abbiamo dati: refactor multi-file, long-context reasoning, debug su codebase esistenti, task lunghi. Sono esattamente i casi in cui ci aspetteremmo che la classifica cambi, e non li abbiamo testati.

La maggior parte delle celle è N=1 (varianza misurata solo su 2 modelli), un solo task, un solo harness, un solo server di inferenza, un solo livello di quantizzazione. Vale come **punto di partenza qualitativo difendibile**, non come benchmark statistico. L'elenco completo dei limiti è in fondo.

---

## TL;DR

**Su scaffold piccolo (CRUD demo), un modello locale 4-bit MLX scelto bene può essere alla pari con cloud frontier**. Il modello locale che ha vinto questo test è `Qwen3.6-35B-A3B-UD-MLX-4bit`, scoring 18/18 in monolithic, 3.5-7 minuti per generare l'app, zero corruption, zero fix umani. Replicato due volte.

**Costo equivalente sui cloud**: Opus 4.7 17/18 a $0.76 per run, Sonnet 4.6 16/18 a $0.32, DeepSeek V4 Flash 17/18 a $0.002. Per questo task, la differenza locale-cloud è dentro il rumore della rubric, ma il costo per run varia di 4 ordini di grandezza.

**Cosa cambia per task più complessi** (refactor multi-file, long-context reasoning, debug profondi) **non l'abbiamo testato**. La conclusione vale solo per scaffold corti.

**Findings tecnici accessori**:

- **Tripletta agentic locale**: per fare tool-calling locale serve allineamento training del modello + chat_template + parser del server. Mistral, Gemma 4, DeepSeek-V2, Qwen2.5-Coder falliscono out-of-the-box su `mlx_lm.server` 0.31.x perché un anello è rotto.
- **GLM-4.7-Flash corruption sistemica in long-context**: 3 run, 3 cifre-preferite diverse (`5+2`, `9`, `0/2/5/9`), pattern strutturale identico. Conferma indipendente nei docs Unsloth ("stays coherent until 3-4K context, then collapses"). Il modello è inutilizzabile in monolithic ma performante in roadmap-a-pezzi (5/6 task pass).
- **Roadmap-a-pezzi non è uniformemente meglio**: salva i modelli fragili (GLM 0/18 → 11/18), ma rompe i modelli capaci (qwen3.6 18/18 → 10/18 perché il context reset tra task elimina la coerenza cross-layer e il frontend si italianizza out-of-spec).
- **Roadmap cloud parzialmente compromesso**: 5/6 sandbox sono stati killati da SIGTERM mid-generation per un bug di orchestrazione del nostro script (process group del padre ucciso prematuramente). Riscoperto a posteriori, da rilanciare.

---

## Stato attuale del repo

Il 2026-05-26 abbiamo deciso di rifare l'esperimento da zero con una metodologia ripulita (i 4 round precedenti avevano confronti monolithic vs roadmap sbilanciati e una serie di bug ricorrenti che il setup non vincolava). I materiali storici sono archiviati ma consultabili come baseline.

**Dove si è fermato (ultimo lavoro: 2026-08-22).**

- **Round 5 booktrack**: fatto solo lo smoke run su `qwen3_coder_30b` (monolithic + roadmap, in `round-5-2026-05-26/`). Mancano il batch sugli altri 3 modelli locali, lo scoring e la fase cloud, il cui orchestratore non è scritto. Le conclusioni pubblicate restano quelle dei round 3-4.
- **Throughput locale** (`throughput/`, 2026-08-17): Qwen3.8-27B denso fa 8,0 tok/s di decode sull'M5, 11,75 con MTP da un fork non rilasciato di mlx-lm; i MoE da 30-35B fanno 40-60 tok/s.
- **GPU affittata** (`cloud-gpu/`, 2026-08-18/19): lo stesso Qwen3.8-27B su vLLM fa 61,3 tok/s su RTX 5090 a 0,69 $/h e 47,2 su RTX PRO 5000 48 GB, che però regge 262K di contesto. Confrontato anche con OpenRouter e Vercel AI Gateway.
- **Hardware usato** (`hardware-locale/`, 2026-08-22): ricerca di mercato, nessuna scheda comprata o misurata. Nessuna si ripaga con l'inferenza; la leva vera è un MoE al posto del denso. Restano quattro verifiche aperte in fondo al file, prima fra tutte se il MoE regge booktrack.
- **Round sull'accesso alla conoscenza** ([`docs/PLAN-knowledge-access.md`](./docs/PLAN-knowledge-access.md), 2026-08-21): piano scritto, non eseguito.

| Da dove partire | Vai a |
|---|---|
| Piano operativo del round 5 (fermo allo smoke run) | [`docs/PLAN.md`](./docs/PLAN.md) |
| Piano del round successivo, accesso alla conoscenza (non eseguito) | [`docs/PLAN-knowledge-access.md`](./docs/PLAN-knowledge-access.md) |
| Velocità di decode, prefill e MTP sull'M5 | [`throughput/`](./throughput/) |
| Qwen3.8-27B su GPU affittata a ore (RunPod + vLLM) | [`cloud-gpu/README.md`](./cloud-gpu/README.md) |
| Comprare una GPU usata invece di affittarla | [`hardware-locale/README.md`](./hardware-locale/README.md) |
| Contratto del task booktrack (`--append-system-prompt` per ogni run) | [`docs/SPEC.md`](./docs/SPEC.md) |
| Cronologia di tutti i round (1-4 archiviati, 5 avviato) | [`HISTORY.md`](./HISTORY.md) |
| Materiali archiviati (sandbox, scoring, script storici) | [`_archive/round-1-to-4-2026-05-19-to-25/`](./_archive/round-1-to-4-2026-05-19-to-25/) |
| Indice archivio (cosa c'è dentro, perché è stato superato) | [`_archive/round-1-to-4-2026-05-19-to-25/INDEX.md`](./_archive/round-1-to-4-2026-05-19-to-25/INDEX.md) |
| Scoring locale (round 3+4) | `_archive/.../docs-historical/RESULTS-MANUAL-2026-05-25.md` |
| Scoring cloud (round 4, con caveat) | `_archive/.../docs-historical/RESULTS-CLOUD-2026-05-25.md` |

---

## Setup ambiente per riprodurre

**Hardware**: MacBook Pro M5, 32 GB unified memory, `wired_limit_mb=28000`.

**Software**:
- Apple MLX: `mlx_lm.server` 0.31.x (`pip install -U mlx-lm`)
- Agent: `@earendil-works/pi-coding-agent` 0.84.2 (`pnpm install -g @earendil-works/pi-coding-agent`), namespace attivo del precedente `@mariozechner/`. I round 1-5 sono girati su versioni diverse (0.73.1, 0.75.x, 0.80.10) e la versione non era registrata: da qui in avanti `METRICS.md` la scrive a ogni run.
- OpenRouter API key in env: `export OPENROUTER_API_KEY=sk-or-...`

**Modelli locali usati** (4-bit MLX, da LM Studio o HF):
- `Qwen/Qwen3-14B-MLX-4bit`
- `lmstudio-community/Qwen3-Coder-30B-A3B-Instruct-MLX-4bit`
- `lmstudio-community/GLM-4.7-Flash-MLX-4bit`
- `unsloth/Qwen3.6-35B-A3B-UD-MLX-4bit`

**Lancio Pi minimal** (no skill, no extensions, no template):
```bash
pi -p --provider mlx-local --model "<path-modello>" \
   --no-skills --no-extensions --no-prompt-templates --no-context-files \
   --mode json --session-dir <sandbox>/sessions "<prompt>"
```

**Lancio Pi cloud via OpenRouter**:
```bash
pi -p --provider openrouter --model "openai/gpt-5.5" \
   --no-skills --no-extensions --no-prompt-templates --no-context-files \
   --mode json --session-dir <sandbox>/sessions "<prompt>"
```

Su Pi 0.75 va modificato `~/.pi/agent/models.json` rimuovendo `quantizations: ["fp8","bf16","fp16"]` dalla config `openrouter.compat.openRouterRouting`, altrimenti modelli closed-source (GPT, Claude, Gemini) ritornano `404 No endpoints found`.

---

## Riproduzione di un singolo test

Il batch locale del round 5 si lancia con l'orchestratore, che inietta `docs/SPEC.md` come system prompt addizionale in entrambe le modalità:

```bash
./scripts/run-local-2026-05-26.sh --dry-run   # elenca modelli e path, non lancia
./scripts/run-local-2026-05-26.sh --smoke     # solo qwen3_coder_30b, mono + roadmap
./scripts/run-local-2026-05-26.sh             # 4 modelli x 2 modalita', 60-90 min
```

Lo script cloud (`run-cloud-2026-05-26.sh`) non è ancora scritto: la fase cloud parte dopo lo scoring del batch locale.

Le singole invocazioni, se vuoi riprodurre una cella a mano:

```bash
# Locale, monolithic con SPEC iniettato
cd <sandbox-vuota>
pi -p --provider mlx-local --model "<path-modello>" \
   --no-skills --no-extensions --no-prompt-templates --no-context-files \
   --append-system-prompt @../../docs/SPEC.md \
   --mode json --session-dir sessions \
   "Implementa l'app booktrack come descritta nello SPEC. Tutto in questa cartella. Procedi."

# Test cloud DeepSeek V4 Flash monolithic (target storico: 17/18 a $0.002)
mkdir -p test-deepseek && cd test-deepseek
pi -p --provider openrouter --model "deepseek/deepseek-v4-flash" \
   --no-skills --no-extensions --no-prompt-templates --no-context-files \
   --mode json --session-dir sessions \
   "Voglio un'app per tracciare i libri che leggo. Backend FastAPI con SQLite, frontend React + Vite. Devo poter aggiungere un libro (titolo, autore, status: to-read/reading/done), vedere la lista, cambiare lo status. Niente login, e' solo per me locale. Genera tutto in questa cartella, procedi senza chiedere conferme."
```

---

## Limiti

- **N=1 per cella** nella maggioranza dei test (varianza misurata solo su 2 modelli locali in monolithic).
- **Un solo task** (booktrack CRUD piccolo, ~150 righe codice generato). Modelli scalano diversamente su task complessi.
- **Un solo harness** (Pi-coding-agent minimal). opencode, aider, cline non testati.
- **Un solo server di inferenza locale** (`mlx_lm.server` 0.31). LM Studio, Ollama, llama.cpp non testati come baseline alternative.
- **Un solo livello di quantization** (4-bit). 6-bit, 8-bit, full-precision non testati.
- **Un solo stile di prompt** (italiano). L'effetto della lingua del prompt sul codice generato è documentato come bug del round 3, non isolato sperimentalmente.
- **Roadmap cloud parzialmente compromesso** da SIGTERM (bug di orchestrazione nostro, non dei modelli), da rilanciare.
- **Scoring soggettivo**: rubric 0-3 su 7 dimensioni, assegnata da subagent Claude con la stessa griglia. Nessuna ground truth, interrater agreement non misurato.

Tre di questi limiti sono stati **causati da errori nostri** scoperti a posteriori: il confronto sbilanciato tra le due modalità nei round 1-4 (da cui il refit del round 5), il SIGTERM che ha ucciso 5 sandbox cloud a metà generazione, e uno script di verifica che grep-ava pattern multi-file e quindi bocciava i modelli che generavano single-file. Sono documentati in `HISTORY.md` invece che rimossi, perché cambiano come vanno letti i numeri di quei round.

---

## Peso del repo

Il clone scarica circa **5 MB**: i transcript sono testo molto ripetitivo e comprimono al ~1%. Il checkout occupa però ~500 MB su disco, quasi tutto in `_archive/`. Per leggere solo il writeup basta la vista web di GitHub.

---

## Licenza

Repo personale, contenuti documentali. Codice generato dai modelli LLM nelle sandbox non è prodotto originale dell'autore: appartiene ai modelli che l'hanno generato e all'autore dei modelli stessi.
