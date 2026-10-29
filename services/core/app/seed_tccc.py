"""Idempotent seed of the TCCC course from the 16 Latvian decks (ADR-0015, ADR-0016, CNT-01).

Run it after `python -m app.tools.bulk_ingest` (knowledge service) has published the decks:

    ZS_PASSWORD=... python -m app.seed_tccc --as instructor1 \
        --core-url http://localhost:8001 --knowledge-url http://knowledge:8002

It works through the two service contracts only, as a person would: it lists documents in knowledge,
then creates the course and its modules through core's course API under an instructor's login. Core
never reads a knowledge table. Rules:

- One module per deck, titled from the deck's title and numbered from its file name. Module 5 has
  no deck and stays absent; the combined decks 12-13, 15-16, and 19-20 are one module each.
- The course is `safety_critical` and starts as a `draft`. Publishing is the content owner's act.
- Running it twice changes nothing. A module that links a deck's document is never touched again,
  so an instructor's edit to its title or order survives. It never deletes or unpublishes.
- It stops before it writes anything when a deck is missing, duplicated, or unexpected.
"""

import argparse
import getpass
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import httpx

# `TCCC modulis 10: Cirkulācija ...` or `TCCC moduļi 12–13: Galvas ...`, as bulk_ingest titles them.
DECK_TITLE = re.compile(r"^TCCC modu(?:lis|ļi) (?P<first>\d+)(?:\s*[–-]\s*(?P<last>\d+))?:\s*\S")

# The deck numbering of the course: module 5 has no deck, three decks cover two modules each.
EXPECTED_DECKS: tuple[tuple[int, int], ...] = (
    (1, 1),
    (2, 2),
    (3, 3),
    (4, 4),
    (6, 6),
    (7, 7),
    (8, 8),
    (9, 9),
    (10, 10),
    (11, 11),
    (12, 13),
    (14, 14),
    (15, 16),
    (17, 17),
    (18, 18),
    (19, 20),
)

COURSE_TITLE = {"lv": "TCCC – kaujā cietušo aprūpe", "en": "TCCC – Tactical Combat Casualty Care"}
COURSE_DESCRIPTION = {
    "lv": "Kurss sastāv no 16 moduļiem, katram viena prezentācija. Šajā kursā nav 5. moduļa.",
    "en": "The course has 16 modules, one slide deck each. This course has no module 5.",
}

EXIT_SETUP = 2


class SeedError(Exception):
    """The seed cannot run: bad arguments, a silent service, or decks that do not match."""


@dataclass(frozen=True)
class Deck:
    first: int
    last: int
    title: str
    document_id: str


def module_title(deck: Deck) -> dict[str, str]:
    """The deck title without the `TCCC ` prefix, in both languages. No English title exists for a
    deck, so `en` repeats the Latvian text instead of inventing a translation."""
    text = deck.title.removeprefix("TCCC ")
    text = text[:1].upper() + text[1:]
    return {"lv": text, "en": text}


def find_decks(documents: Sequence[dict]) -> list[Deck]:
    """The course's decks among the published documents, in deck order. Raises `SeedError` unless
    exactly the expected decks are there, each once."""
    found: dict[tuple[int, int], list[Deck]] = {}
    for doc in documents:
        match = DECK_TITLE.match(doc.get("title", ""))
        version = doc.get("latest_version") or {}
        if not match or version.get("status") not in ("published", "approved"):
            continue
        first = int(match["first"])
        last = int(match["last"] or first)
        found.setdefault((first, last), []).append(Deck(first, last, doc["title"], doc["id"]))
    problems = []
    missing = [key for key in EXPECTED_DECKS if key not in found]
    unexpected = [key for key in found if key not in EXPECTED_DECKS]
    duplicated = [key for key, decks in found.items() if len(decks) > 1]
    for label, keys in (
        ("missing", missing),
        ("unexpected", unexpected),
        ("duplicated", duplicated),
    ):
        if keys:
            problems.append(f"{label} decks: " + ", ".join(label_of(*key) for key in sorted(keys)))
    if problems:
        raise SeedError("; ".join(problems))
    return [found[key][0] for key in EXPECTED_DECKS]


def label_of(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}-{last}"


@dataclass
class Outcome:
    course_id: str
    course_created: bool
    modules_added: int
    modules_kept: int


def fail(response: httpx.Response, what: str) -> SeedError:
    return SeedError(f"{what} failed: HTTP {response.status_code} {response.text[:200]}")


def find_course(core: httpx.Client) -> dict | None:
    response = core.get("/v1/catalog/courses")
    if response.status_code != 200:
        raise fail(response, "listing courses")
    same = [c for c in response.json() if c["title"].get("lv") == COURSE_TITLE["lv"]]
    if len(same) > 1:
        raise SeedError(
            f"{len(same)} courses are titled {COURSE_TITLE['lv']!r}; remove the extra ones"
        )
    return same[0] if same else None


def seed_course(core: httpx.Client, decks: Sequence[Deck]) -> Outcome:
    """Create the course if it does not exist, then add each deck's module that it lacks."""
    existing = find_course(core)
    created = existing is None
    if created:
        response = core.post(
            "/v1/courses",
            json={
                "title": COURSE_TITLE,
                "description": COURSE_DESCRIPTION,
                "safety_critical": True,
                "group_ids": [],
            },
        )
        if response.status_code != 201:
            raise fail(response, "creating the course")
        course = response.json()
    else:
        response = core.get(f"/v1/courses/{existing['id']}")
        if response.status_code != 200:
            raise fail(response, "reading the course")
        course = response.json()
    linked = {module["document_id"] for module in course["modules"]}
    added = kept = 0
    for position, deck in enumerate(decks, start=1):
        if deck.document_id in linked:
            kept += 1
            continue
        if course["status"] == "published":
            raise SeedError("the course is published and lacks a module; unpublish it first")
        response = core.post(
            f"/v1/courses/{course['id']}/modules",
            json={
                "title": module_title(deck),
                "document_id": deck.document_id,
                "position": position,
            },
        )
        if response.status_code != 201:
            raise fail(response, f"adding the module for deck {label_of(deck.first, deck.last)}")
        added += 1
    return Outcome(course["id"], created, added, kept)


def list_documents(knowledge: httpx.Client) -> list[dict]:
    response = knowledge.get("/v1/documents")
    if response.status_code != 200:
        raise fail(response, "listing documents")
    return response.json()


def login(core_url: str, username: str, password: str) -> str:
    try:
        response = httpx.post(
            f"{core_url.rstrip('/')}/v1/auth/login",
            json={"username": username, "password": password},
            timeout=30,
        )
    except httpx.HTTPError as exc:
        raise SeedError(f"cannot reach the login service at {core_url}: {exc}") from exc
    if response.status_code != 200:
        raise SeedError(f"login as {username} failed (HTTP {response.status_code})")
    return response.json()["access_token"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.seed_tccc", description=__doc__)
    parser.add_argument(
        "--core-url", default=os.environ.get("ZS_CORE_URL", "http://localhost:8001")
    )
    parser.add_argument(
        "--knowledge-url", default=os.environ.get("ZS_KNOWLEDGE_URL", "http://localhost:8002")
    )
    parser.add_argument(
        "--as",
        dest="username",
        default=os.environ.get("ZS_USERNAME"),
        help="an instructor's login (env ZS_USERNAME); the password: ZS_PASSWORD or a prompt",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if not args.username:
            raise SeedError("name the login with --as USER (or ZS_USERNAME)")
        password = os.environ.get("ZS_PASSWORD") or getpass.getpass(
            f"Password for {args.username}: "
        )
        headers = {"Authorization": f"Bearer {login(args.core_url, args.username, password)}"}
        with (
            httpx.Client(
                base_url=args.knowledge_url.rstrip("/"), headers=headers, timeout=30
            ) as knowledge,
            httpx.Client(base_url=args.core_url.rstrip("/"), headers=headers, timeout=60) as core,
        ):
            outcome = seed_course(core, find_decks(list_documents(knowledge)))
    except (SeedError, httpx.HTTPError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_SETUP
    state = "created" if outcome.course_created else "found"
    print(
        f"course {outcome.course_id} {state}: {outcome.modules_added} modules added, "
        f"{outcome.modules_kept} already there"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
