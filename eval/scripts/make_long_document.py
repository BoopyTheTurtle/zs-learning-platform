"""Write the synthetic long document of the `synthetic-long` corpus (#270).

Invented Latvian text only (ADR-0008). The document has 40 chapters of three numbered sections
and three annexes, so a fact can sit at "page 50" or in an annex. Filler paragraphs come from a
fixed word list and a seeded generator: the output is the same on every run, and no filler
sentence repeats a planted fact. Run it from `eval/`:

    uv run python scripts/make_long_document.py
"""

import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data/production/synthetic-long/docs/reglaments.html"

# The filler shares no content word with a question (a word that fills every chunk cannot find
# one): the text ranks by what is distinctive, as a real document does not, so this corpus
# measures the pipeline's reading of units and not its luck with common words.
TOPICS = [
    "telšu",
    "sakaru",
    "kurināmā",
    "ūdens",
    "apģērba",
    "sardzes",
    "sanitārā",
    "ugunsdzēsības",
    "noliktavas",
    "maršruta",
    "meža",
    "instrumentu",
    "kartes",
    "atkritumu",
    "elektrības",
    "apmācību",
    "pārsēju",
    "mantu",
    "kuģu",
    "ziemas",
]
OBJECTS = [
    "inventāru",
    "grafiku",
    "sarakstu",
    "atskaiti",
    "plānu",
    "kārtību",
    "reģistru",
    "pārskatu",
    "izsniegšanas lapu",
    "pieņemšanas protokolu",
]
ACTORS = [
    "Rotas virsnieks",
    "Vada komandieris",
    "Noliktavas pārzinis",
    "Grupas vadītājs",
    "Atbildīgais instruktors",
    "Štāba rakstvedis",
]
VERBS = ["sakārto", "noformē", "apkopo", "izdod", "atzīmē", "sakopo", "izskata"]
WHEN = [
    "pirms nometnes atvēršanas",
    "pēc katras maiņas",
    "pēc vingrinājuma beigām",
    "pirms izbraukšanas",
    "pēc inventāra pārskata",
    "kopā ar nodaļas pārstāvi",
]

# chapter.section -> a fact paragraph. Each fact is unique in the document.
FACTS = {
    "12.2": "Smilšu maisu rezerve ir simts divdesmit maisu, un to glabā zem nojumes.",
    "24.1": "Lauka virtuves tvaika katla pārbaudi veic reizi sešās nedēļās.",
    "28.2": "Rezerves pārtikas krājumus pārbauda ik pēc četrpadsmit dienām.",
    "31.1": "Akumulatoru uzlādes žurnālu glabā trīs gadus.",
    "33.3": "Evakuācijas signāls ir trīs gari skaņas signāli pēc kārtas.",
    "35.2": "Ģeneratora degvielas tvertnes tilpums ir divsimt litru.",
    "39.3": "Noslēguma pārbaudes aktu paraksta nometnes komandants un viens liecinieks.",
}
ANNEXES = {
    "A": (
        "Radiosakaru tabula",
        [
            "Rezerves radiofrekvence ir četrdesmit viens komats divi pieci nulle megaherci.",
            "Izsaukuma zīme dežurantam ir Bāka.",
        ],
    ),
    "B": (
        "Maiņu laiki",
        [
            "Dežurējošo virsnieku maiņa notiek pusastoņos no rīta.",
            "Naktsdežuranta maiņa notiek vienpadsmitos vakarā.",
        ],
    ),
    "C": (
        "Uzskaites veidlapas",
        [
            "Munīcijas uzskaites veidlapas kods ir MU-17.",
            "Degvielas izsniegšanas veidlapas kods ir DG-04.",
        ],
    ),
}


def filler(rng: random.Random, n: int) -> str:
    out = []
    for _ in range(n):
        out.append(
            f"{rng.choice(ACTORS)} {rng.choice(VERBS)} {rng.choice(TOPICS)} "
            f"{rng.choice(OBJECTS)} {rng.choice(WHEN)}."
        )
    return " ".join(out)


def build() -> str:
    rng = random.Random(270)
    parts = [
        '<!DOCTYPE html>\n<html lang="lv">\n<head><meta charset="utf-8">'
        "<title>Izdomātais nometnes reglaments</title></head>\n<body>\n"
        "<h1>Izdomātais nometnes reglaments</h1>\n"
    ]
    for chapter in range(1, 41):
        parts.append(f"<h2>{chapter}. Nodaļa {chapter}</h2>\n")
        for section in range(1, 4):
            number = f"{chapter}.{section}"
            parts.append(f"<h3>{number} {rng.choice(TOPICS).capitalize()} jautājumi</h3>\n")
            for _ in range(4):
                parts.append(f"<p>{filler(rng, 5)}</p>\n")
            if number in FACTS:
                parts.append(f"<p>{FACTS[number]}</p>\n")
    for letter, (title, lines) in ANNEXES.items():
        parts.append(f"<h2>Pielikums {letter}. {title}</h2>\n")
        for line in lines:
            parts.append(f"<p>{line}</p>\n")
        parts.append(f"<p>{filler(rng, 4)}</p>\n")
    parts.append("</body>\n</html>\n")
    return "".join(parts)


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print(OUT, OUT.stat().st_size, "bytes")
