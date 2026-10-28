"""Checks that run before any model call: provenance, hosted gates, public data only."""

import fnmatch
import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from zs_eval.dataset import Dataset

ROOT = Path(__file__).resolve().parent.parent
HOSTED_ENV = "EVAL_ALLOW_HOSTED"


class Refused(Exception):
    """The harness will not run this configuration."""


@dataclass(frozen=True)
class Target:
    provider: str
    locality: str
    showcase: bool
    model: str
    model_source: str  # "gateway" or "override"
    config_version: str
    register_row: str | None


def load_models(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "models.yaml").read_text(encoding="utf-8"))


def excluded_names(register: Path | None = None) -> list[str]:
    """Family names from the register's "Excluded" table, lowercased, first words only.

    The names live in the register alone. A cell such as "X family" or "A, B, C" becomes one name
    per item; cells that describe a rule rather than a name ("Any derivative of ...") are skipped.
    """
    path = register or ROOT.parent / load_models()["register"]
    text = path.read_text(encoding="utf-8")
    section = re.search(r"^## Excluded\n(.*?)(?=^## )", text, re.M | re.S)
    names: list[str] = []
    for line in (section.group(1) if section else "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or cells[0] in ("Model or family", "---") or set(cells[0]) <= {"-"}:
            continue
        first = re.sub(r"\(.*?\)", "", cells[0])
        if first.lower().startswith("any "):
            continue
        for item in re.split(r",| and ", first):
            word = re.sub(r"[^A-Za-z0-9 ]", "", item).strip().split(" ")[0].lower()
            if re.fullmatch(r"v\d+|finetunes|models", word) or not word or word in names:
                continue
            names.append(word)
    return names


def is_excluded(model: str, names: list[str]) -> str | None:
    """The excluded name an id carries, if any: a token equal to it, or the name plus digits."""
    tokens = [t for t in re.split(r"[^a-z0-9]+", model.lower()) if t]
    for name in names:
        for token in tokens:
            if token == name or re.fullmatch(re.escape(name) + r"\d+[a-z]?", token):
                return name
            if len(name) >= 4 and token.startswith(name):
                return name
    return None


def check_model(model: str, kind: str = "chat", allowed: dict | None = None) -> str:
    """Return the register row of an allowed model id, or raise Refused."""
    allowed = allowed or load_models()
    lowered = model.lower()
    banned = is_excluded(lowered, excluded_names())
    if banned:
        raise Refused(
            f"model '{model}' matches the excluded family '{banned}' in the register (ADR-0013); "
            "the harness will not run it"
        )
    for row in allowed[kind]:
        if fnmatch.fnmatchcase(lowered, row["pattern"].lower()):
            return row["register_row"]
    raise Refused(
        f"model '{model}' has no row in eval/models.yaml. Add it to docs/models/register.md "
        "first and get the owner's decision (ADR-0013)."
    )


def check_target(info: dict, override: str | None, data: Dataset, kind: str = "chat") -> Target:
    """Decide from /v1/models whether this gateway configuration may be scored."""
    provider = info.get("provider", "")
    locality = info.get("locality", "")
    showcase = bool(info.get("showcase"))
    model = override or info.get("chat_model" if kind == "chat" else "embedding_model", "")
    if provider == "mock":
        return Target(
            provider, locality, showcase, model, "gateway", info.get("config_version", ""), None
        )
    row = check_model(model, kind)
    if locality != "local":
        if not showcase:
            raise Refused(
                f"the gateway reports locality '{locality}' without the showcase flag; "
                "hosted use needs GATEWAY_HOSTED_SHOWCASE (ADR-0014)"
            )
        if os.environ.get(HOSTED_ENV) != "1":
            raise Refused(
                f"the gateway serves a hosted model. Set {HOSTED_ENV}=1 to confirm this run sends "
                "public synthetic data only (ADR-0014)"
            )
        not_public = [d.id for d in data.documents.values() if d.classification != "public"]
        if not_public:
            raise Refused(f"hosted runs need public documents only; found {not_public}")
    return Target(
        provider=provider,
        locality=locality,
        showcase=showcase,
        model=model,
        model_source="override" if override else "gateway",
        config_version=info.get("config_version", ""),
        register_row=row,
    )
