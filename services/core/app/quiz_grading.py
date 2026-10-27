"""Question types for the lesson test: what a learner sees, how an answer is read and graded.

The server decides correctness. `public_question` is the only way a question leaves the
service before submission, and it copies named fields, so the correct answer, the
explanation, and the critical flag cannot leak by accident (LRN-06, ADR-0011).

Supported types: single_choice, true_false, order, tap_on_picture. The content format also
allows multiple_choice, match_pairs, and short_situation; the test does not serve those yet.
"""

import random
from typing import Any

SUPPORTED_TYPES = ("single_choice", "true_false", "order", "tap_on_picture")


class AnswerError(ValueError):
    """The submitted answer cannot be read for this question type."""


def is_servable(question: dict[str, Any]) -> bool:
    """A learner can answer this question: its type is supported and it has what it needs."""
    kind = question["type"]
    if kind not in SUPPORTED_TYPES:
        return False
    options = question["options"]
    if kind == "tap_on_picture":
        return bool(question["image"]) and len(options) >= 2 and all("area" in o for o in options)
    if kind in ("single_choice", "order"):
        return len(options) >= 2
    return True


def _option_ids(question: dict[str, Any]) -> list[str]:
    return [o["id"] for o in question["options"]]


def parse_answer(question: dict[str, Any], raw: Any) -> dict[str, Any]:
    """Check the shape of an answer and return it in the content format. Raises AnswerError."""
    kind = question["type"]
    key = {
        "single_choice": "option",
        "true_false": "value",
        "order": "order",
        "tap_on_picture": "zone",
    }.get(kind)
    if key is None:
        raise AnswerError(f"question type {kind} is not served")
    if not isinstance(raw, dict) or set(raw) != {key}:
        raise AnswerError(f"{kind} answers look like {{{key}: ...}}")
    value = raw[key]
    ids = _option_ids(question)
    if kind in ("single_choice", "tap_on_picture"):
        if not isinstance(value, str) or value not in ids:
            raise AnswerError(f"{key} must be one of the question's options")
    elif kind == "true_false":
        if not isinstance(value, bool):
            raise AnswerError("value must be true or false")
    else:
        if (
            not isinstance(value, list)
            or not all(isinstance(v, str) for v in value)
            or sorted(value) != sorted(ids)
        ):
            raise AnswerError("order must list every item once")
    return {key: value}


def is_correct(question: dict[str, Any], answer: dict[str, Any]) -> bool:
    """Compare a parsed answer with the approved one."""
    return answer == question["answer"]


def _shuffled_items(question: dict[str, Any], seed: str) -> list[dict[str, Any]]:
    """Items of an order question in a stable random order that differs from the answer."""
    items = list(question["options"])
    target = question["answer"]["order"]
    rng = random.Random(seed)
    for _ in range(20):
        rng.shuffle(items)
        if [i["id"] for i in items] != target:
            break
    return items


def public_question(
    question: dict[str, Any], lang: str, module_id: str, seed: str
) -> dict[str, Any]:
    """The question as a learner may see it before answering: no answer, no explanation."""
    kind = question["type"]
    if kind == "true_false":
        options: list[dict[str, Any]] = []
    elif kind == "order":
        options = [
            {"id": o["id"], "text": o["text"][lang]} for o in _shuffled_items(question, seed)
        ]
    else:
        options = []
        for o in question["options"]:
            entry = {"id": o["id"], "text": o["text"][lang]}
            if "area" in o:
                entry["area"] = o["area"]
            options.append(entry)
    payload: dict[str, Any] = {
        "id": question["id"],
        "version": question["version"],
        "type": kind,
        "text": question["text"][lang],
        "options": options,
    }
    if question["image"]:
        filename = question["image"].removeprefix("images/")
        payload["image"] = {"url": f"/v1/content/images/{module_id}/{filename}"}
    return payload
