# PLAN - Accesso alla conoscenza per un modello piccolo

Round successivo, numero da assegnare alla chiusura di quello corrente. Scritto il
2026-08-21, non ancora eseguito.

## 1. Domanda di ricerca

Quanto del divario di conoscenza di un modello piccolo si chiude dandogli accesso a
conoscenza esterna, e soprattutto: **il modello capisce quando deve consultarla?**

La prima metà della domanda ha già una risposta in letteratura. La seconda no, ed è
quella che decide se un 27B con una buona base di conoscenza sia un default praticabile
o solo un motore che sbaglia con più fonti a disposizione.

## 2. Cosa dice la letteratura, e cosa manca

- Gli autori di [SimpleQA Verified](https://arxiv.org/html/2509.07968v1) dichiarano che
  abilitare i tool porta a "near perfect performance", e per questo prescrivono il
  benchmark per la sola factuality parametrica. Sulla conoscenza fattuale pura il
  retrieval non riduce il divario: lo dissolve.
- Nel [QA in kazako](https://www.mdpi.com/2078-2489/16/11/943) un modello 8B passa da
  0.427 closed-book a 0.867 con *Ideal RAG*, contro 0.869 di GPT-4o. Ma "ideal" significa
  che il documento giusto viene fornito: è il limite superiore, non il caso reale.
- [Prior dominance](https://arxiv.org/pdf/2606.23695) misura quanto un modello ignora il
  documento recuperato preferendo la propria conoscenza parametrica, e riporta che i
  modelli più grandi mostrano prior più forti. Se regge, gioca a favore dei piccoli:
  hanno meno da difendere.

Il buco: gli studi RAG **danno** il contesto al modello. Qui il modello deve andarselo a
prendere. La differenza è fra "sa usare un documento" e "sa di doverne cercare uno", cioè
la calibrazione, che nessuno dei lavori trovati misura in setting agentico offline.

Nota metodologica: un riassunto di ricerca attribuiva a SimpleQA Verified gap di 34.7 pp
per Phi-3.5-mini e 25.6 pp per Qwen3-4B. Andando al paper, quei numeri non ci sono. Ogni
dato citato qui è stato verificato alla fonte primaria.

## 3. Ipotesi

1. **H1, il divario fattuale si chiude.** Con accesso a ricerca, l'accuratezza di
   qwen3.8-27b su domande fattuali sale a livelli da modello di frontiera.
2. **H2, la calibrazione non si compra.** Il tasso di consultazione è inferiore al tasso
   di domande fuori dalla conoscenza parametrica: il modello risponde a memoria proprio
   dove dovrebbe cercare. Falsificabile: se consulta ogni volta che serve, H2 cade.
3. **H3, la procedura sostituisce la calibrazione.** Una regola procedurale nel master
   prompt ("prima di affermare una versione o un'API, interroga la fonte") alza il tasso
   di consultazione più di qualunque istruzione generica sull'accuratezza. È la stessa
   forma di regola che ha funzionato nel lavoro sull'harness: azioni osservabili, non
   principi.
4. **H4, il divario di ragionamento resta.** Su domande che richiedono inferenza e non
   richiamo, l'accesso alla conoscenza non sposta il risultato. Controllo di validità:
   se salisse anche lì, staremmo misurando altro (contaminazione o leak nel prompt).

## 4. Metodo, tre fasi con cancello fra una e l'altra

Ogni fase si esegue solo se la precedente dà segnale. Il principio è quello già usato per
il reviewer: misurare il motore con lo strumento più economico prima di costruire
l'infrastruttura.

### Fase 0 - Sonda, senza costruire niente

Due bracci sullo stesso modello, `qwen/qwen3.8-27b` e `qwen/qwen3.8-27b:online` via
OpenRouter, temperature 0. Il suffisso `:online` attiva il plugin web (Exa per i modelli
non nativi, 0,007 $ per richiesta fino a 10 risultati) e non richiede alcun codice.

- Dataset A, fattuale: 150 domande campionate da SimpleQA. Verifica H1 e H2.
- Dataset B, controllo di ragionamento: 50 domande. Verifica H4.
- Grading con `gemini-2.5-flash-lite` come giudice, lo stesso già configurato e misurato
  per il permission gate, col metodo di grading ufficiale di SimpleQA.

Cancello: se il braccio con ricerca non chiude gran parte del divario su A, la tesi cade
e le fasi successive non si fanno.

### Fase 1 - Conoscenza tecnica dentro pi

Il divario che conta davvero per un coding agent non sono i fatti del mondo, è il
cutoff: versioni, API, modelli correnti. Qui il modello deve decidere da solo di
consultare, quindi si misura la calibrazione, non solo l'accuratezza.

- Un MCP di documentazione collegato a pi tramite `pi-mcp-adapter`, già installato.
- Benchmark da costruire: domande su librerie e API con risposta verificabile e
  posteriore al cutoff, dove la risposta parametrica è plausibile ma sbagliata. Questa è
  la parte di lavoro vera della fase.
- Tre celle: senza tool, con tool e nessuna istruzione, con tool più regola procedurale
  (H3).

### Fase 2 - Corpus offline

Lo scenario "internet in locale": Kiwix con Wikipedia (~25 GB senza media, ~101 GB con
immagini) e Stack Exchange (~134 GB), interrogati dal modello locale su M5 32 GB.

- Retrieval ibrido: la full-text di Kiwix (Xapian, BM25) su tutto il corpus, vettoriale
  solo su un sottoinsieme curato. Embeddare l'intero corpus su questo hardware non è
  praticabile e non serve a rispondere alla domanda.
- Il retrieval deve restituire sezioni, non articoli interi: su un modello piccolo i
  distrattori nel contesto costano più di quanto renda il materiale in più.
- Confronto: stesso modello con corpus offline contro ricerca web live, sulle stesse
  domande.

## 5. Metriche

L'accuratezza da sola non risponde alla domanda. Per ogni cella:

- **Corrette / sbagliate / non tentate**, separate come nel protocollo SimpleQA.
- **Allucinazioni**, cioè le sbagliate-tentate. Il numero che conta per H1: la ricerca le
  converte in corrette, in "non so", o le lascia dove sono?
- **Tasso di consultazione**: quante volte il modello ha interrogato la fonte sul totale
  delle domande che lo richiedevano. È la metrica di H2 e non compare negli studi RAG
  classici, dove il contesto è dato.
- **Costo e latenza per domanda**, per braccio. La tesi di partenza è economica: senza il
  costo, il confronto con un modello di frontiera non significa niente.

## 6. Costi e sforzo

Fase 0: circa 400 chiamate fra i due bracci più il grading, sotto i 3 dollari, con il
grosso nelle ricerche Exa. Da riverificare al momento dell'esecuzione e da approvare
prima del batch, non a consuntivo. Sforzo: 2-3 ore di script più 1-2 ore di run.

Fase 1 e 2: da stimare alla fine della fase precedente. La fase 2 richiede spazio disco
per il corpus e tempo di download, non spesa di API.

## 7. Out of scope

- Fine-tuning e qualunque modifica dei pesi: qui si misura l'accesso alla conoscenza, non
  il modello.
- Confronto fra motori di ricerca. La fase 0 usa il default di OpenRouter, non è una
  valutazione di Exa.
- La quantizzazione. Le fasi 0 e 1 girano su qwen3.8-27b full precision via OpenRouter:
  **i risultati non si trasferiscono al 4-bit locale**, che è una configurazione diversa
  e va misurata a parte. Solo la fase 2 tocca il locale, e lì il confronto va letto
  tenendo conto che cambiano insieme quantizzazione e fonte.

## 8. Rischi noti

- **Contaminazione**: SimpleQA è pubblico e può essere nei dati di training. Mitigazione
  parziale: il braccio closed-book fa da riferimento interno, e il confronto è fra bracci
  dello stesso modello, non fra modelli.
- **Il giudice sbaglia**: il grading è affidato a un LLM. Mitigazione: campione di 20
  giudizi ricontrollati a mano, come per il permission gate.
- **Rumore fra run**: su questo modello via OpenRouter si è già osservato un caso di
  differenza su run identiche a temperature 0, perché il routing manda a backend diversi.
  Serve almeno una ripetizione per cella prima di dichiarare significativo un delta
  piccolo.
- **N=1 sul modello**: come per i round precedenti, un solo modello sotto test non
  autorizza conclusioni generali sui modelli piccoli.
