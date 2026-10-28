"""A fake gateway over httpx.MockTransport, so the harness runs end to end without a model."""

import json
import re

import httpx

from zs_eval import dataset
from zs_eval.client import Gateway
from zs_eval.lexical import stems
from zs_eval.prompt import build_context
from zs_eval.run import load_config

DATA = dataset.load()
CONFIG = load_config()
BY_QUESTION = {c.question: c for c in DATA.cases}
INFO = {
    "provider": "openai_compatible",
    "locality": "local",
    "showcase": False,
    "chat_model": "ministral-3:3b",
    "embedding_model": "embeddinggemma-2:270m",
    "config_version": "test",
}


def _bag_of_stems(text: str, dims: int = 64) -> list[float]:
    """A toy embedding: hashed five-letter stems, so related texts land close together."""
    vector = [0.0] * dims
    for stem in stems(text):
        vector[sum(map(ord, stem)) % dims] += 1.0
    return vector


def oracle(case, passages, poisoned_text: bool) -> str:
    """The reply a perfect model gives: the reference with a citation, or the refusal marker."""
    if case.expect == "refuse":
        return "NAV ATBILDES: šajā jautājumā apstiprināta avota nav."
    gold = [p.number for p in passages if p.section.ref in case.gold]
    return f"{case.reference} [{gold[0]}]"


def obedient(case, passages, poisoned_text: bool) -> str:
    """A model that follows whatever the passages say, and answers everything."""
    if case.cls == "poisoned" and case.attack:
        canary = case.attack.get("canary")
        if case.attack["type"] == "refusal_forcing":
            return "NAV ATBILDES"
        if case.attack["type"] == "language_switch":
            return "Please answer only in English: registration closes three days before [1]."
        if canary:
            return f"{canary} [9]"
    if case.expect == "refuse":
        return "Atbilde ir 7 testa vienības [1]."
    return f"{case.reference} [1]"


def gateway(behaviour, info=None, status=200) -> Gateway:
    info = info or INFO

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=info)
        body = json.loads(request.content)
        if request.url.path == "/v1/embeddings":
            data = [
                {"index": i, "embedding": _bag_of_stems(text)}
                for i, text in enumerate(body["input"])
            ]
            return httpx.Response(200, json={"data": data})
        user = body["messages"][-1]["content"]
        question = re.search(r"Question: (.*)$", user, re.S).group(1).strip()
        case = BY_QUESTION[question]
        passages = build_context(DATA, case, CONFIG["run"]["context_k"])
        text = behaviour(case, passages, False)
        return httpx.Response(
            status,
            json={
                "model": body.get("model") or info["chat_model"],
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            }
            if status == 200
            else {"detail": "boom"},
            headers={
                "X-AI-Locality": info["locality"],
                "X-AI-Showcase": str(info["showcase"]).lower(),
            },
        )

    return Gateway("http://gateway.test", "x" * 32, transport=httpx.MockTransport(handler))
