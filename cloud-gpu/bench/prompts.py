"""Il repertorio di prompt: task veri del dominio di questo repo, non frasi di prova.

Ogni voce porta con se' i controlli automatici che si possono fare sull'output.
I controlli sono deboli per costruzione (grep e aritmetica): servono a far emergere
i fallimenti grossi senza leggere tutto, non a dare un voto. Gli output integrali
finiscono in results/ e vanno letti, come lo scoring manuale del resto del repo.
"""

import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]


def _sorgenti(*nomi: str) -> str:
    return "\n\n".join((REPO / "scripts" / n).read_text() for n in nomi)


# --------------------------------------------------------------- i controlli

def c_backend(t: str) -> list[tuple[str, bool]]:
    """Lo SPEC di booktrack e' un contratto verificabile: lo status e' un enum
    letterale e i field name sono in inglese. Sono esattamente i punti su cui i
    modelli piu' deboli scivolano, italianizzando l'enum o rinominando i campi."""
    b = t.lower()
    return [
        ("usa FastAPI", "fastapi" in b),
        ("registra le route", "@app." in t or "include_router" in t),
        ("enum letterale to-read/reading/done", all(v in b for v in ("to-read", "reading", "done"))),
        ("nessun enum italianizzato", not any(v in b for v in ("da-leggere", "in-lettura", "letto"))),
        ("field name inglesi", all(f'"{c}"' in t or f"'{c}'" in t or f"{c}:" in t or f"{c} " in t
                                   for c in ("title", "author", "status"))),
        ("distingue 404", "404" in t),
        ("SQLite su disco", "sqlite" in b),
    ]


def c_aritmetica(t: str) -> list[tuple[str, bool]]:
    """Break-even fra un portatile gia' comprato e una GPU a ore. La risposta giusta
    e' 8235 ore (2800 / 0,34); tolleriamo l'arrotondamento e la forma.

    Lo spazio fra le migliaia va tolto PRIMA di cercare i numeri: '8 235' scritto
    cosi' e' la forma tipografica corretta in italiano, e una regex ingenua ci legge
    dentro un 8 e un 235, dichiarando sbagliata una risposta giusta. E' successo, e
    non e' la prima volta in questo repo che un controllo automatico sottostima."""
    normale = re.sub(r"(?<=\d)[\s\u00a0\u202f\u2009](?=\d)", "", t)
    numeri = [float(x.replace(".", "").replace(",", ".")) for x in re.findall(r"\d[\d.,]*", normale)]
    return [
        ("cita il rapporto corretto (~8200 ore)", any(7500 <= n <= 9000 for n in numeri)),
        ("risponde in italiano", bool(re.search(r"\b(ore|costo|quindi|perche)", t, re.I))),
    ]


def c_lettura_codice(t: str) -> list[tuple[str, bool]]:
    """Un controllo per ciascuna delle tre domande poste, e nient'altro.

    La versione precedente pretendeva che l'output nominasse i tre modelli o il
    confronto denso/MoE, che il prompt non chiede: penalizzava il modello per non
    aver risposto a una domanda che non gli era stata fatta. Un controllo va scritto
    guardando il prompt, non guardando cosa ci si aspetta di leggere."""
    b = t.lower()
    return [
        ("1. ha capito che misurano token al secondo",
         "token" in b and ("second" in b or "tok/s" in b or "tps" in b)),
        ("2. spiega l'effetto di max-tokens 16 (isola il prefill)",
         ("prefill" in b or "prompt" in b)
         and ("isol" in b or "generaz" in b or "decode" in b or "lettura" in b)),
        ("3. indica un difetto metodologico",
         any(x in b for x in ("ripetizion", "campione", "varianza", "warm",
                              "singolo prompt", "un solo prompt", "statistic"))),
    ]


def c_italiano(t: str) -> list[tuple[str, bool]]:
    """Il repo scrive in italiano. La quantizzazione a 4 bit degrada per prime le
    lingue diverse dall'inglese, e il sintomo tipico e' l'accento perso o l'inglese
    che rientra dalla finestra."""
    return [
        ("usa accenti veri", bool(re.search(r"[àèéìòù]", t))),
        ("non ripiega sull'apostrofo", not re.search(r"\b(perche'|piu'|e' )", t)),
        ("niente inglese di riporto", not re.search(r"\b(the|throughput is|however)\b", t)),
        ("lunghezza plausibile", len(t.split()) >= 80),
    ]


# ------------------------------------------------------------------ il repertorio
# (chiave, categoria, max_token, prompt, controlli)

SUITE = [
    (
        "codice-breve", "generazione", 400,
        "Scrivi una funzione Python che, dato un file JSON di eventi con campi timestamp "
        "e tipo, raggruppa gli eventi per giorno e restituisce un dizionario ordinato. "
        "Gestisci timestamp in formato ISO 8601 con timezone. Includi docstring e type hints.",
        lambda t: [("contiene una funzione", "def " in t),
                   ("ha type hints", "->" in t or ": str" in t or ": dict" in t),
                   ("gestisce ISO 8601", "fromisoformat" in t or "iso" in t.lower())],
    ),
    (
        "backend-spec", "generazione lunga", 2500,
        "Scrivi il backend completo di booktrack in FastAPI con SQLite.\n\n"
        "Vincoli non negoziabili:\n"
        "- Lo status di un libro e' un enum letterale: to-read, reading, done. "
        "Nessun altro valore, nessuna traduzione italiana del valore interno.\n"
        "- Ogni libro ha id intero generato dal backend.\n"
        "- I field name del payload BE-FE sono letterali e in inglese: id, title, author, status.\n"
        "- Endpoint: creare un libro, elencare i libri, cambiare lo status di un libro.\n"
        "- Il database SQLite vive su disco e sopravvive al riavvio.\n"
        "- 404 su id inesistente, 422 o 400 su body invalido.\n"
        "- Tutte le route registrate in main.py.\n\n"
        "Dammi il contenuto dei file, uno per uno, con il percorso in testa.",
        c_backend,
    ),
    (
        "ragionamento-costi", "ragionamento", 1200,
        "Un MacBook Pro M5 da 32 GB costa 2.800 euro e genera 8,0 token al secondo con "
        "Qwen3.8-27B a 4 bit. Una GPU affittata a ore costa 0,34 dollari l'ora e con lo "
        "stesso modello ne genera circa 57 al secondo di tetto teorico.\n\n"
        "Assumendo per semplicita' 1 euro = 1 dollaro e ignorando l'elettricita':\n"
        "1. Dopo quante ore di GPU affittata si spende quanto il portatile?\n"
        "2. A parita' di token prodotti, quale dei due costa meno per token, e di quanto?\n"
        "3. Quale delle due assunzioni implicite in questo calcolo e' piu' fragile, e perche'?\n\n"
        "Mostra i passaggi. Rispondi in italiano.",
        c_aritmetica,
    ),
    (
        "lettura-codice", "contesto lungo", 800,
        "Leggi questi due script bash.\n\n" + _sorgenti("bench-throughput.sh", "bench-prefill.sh") +
        "\n\nDomande, una risposta breve per ciascuna:\n"
        "1. Cosa misurano insieme, e perche' sono due script e non uno?\n"
        "2. Il secondo script usa max-tokens 16: che effetto ha sulla misura?\n"
        "3. Indica un difetto metodologico concreto di uno dei due.",
        c_lettura_codice,
    ),
    (
        "italiano-tecnico", "prosa italiana", 900,
        "Scrivi la sezione 'Perimetro di validita'' di un rapporto tecnico su un banco "
        "di prova che ha misurato la velocita' di un modello linguistico da 27 miliardi "
        "di parametri quantizzato a 4 bit, su una sola GPU affittata a ore, con un solo "
        "prompt e tre ripetizioni.\n\n"
        "Devi dire cosa quei numeri autorizzano a concludere e cosa no, senza attenuare. "
        "Italiano tecnico, niente elenchi puntati, 150-250 parole.",
        c_italiano,
    ),
]
