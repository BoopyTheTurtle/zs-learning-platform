"""Drafting runs as a job (#242). `settle` turns the job's end into the answer the call gave
before that ticket, so the tests of the validator, the prompt, and the page ranges keep reading
the result as they did. The test client runs the job before the call returns."""

import json
from types import SimpleNamespace

FAILED = {
    "ai_unavailable": (503, "ai_unavailable"),
    "ai_disabled": (503, "ai_disabled"),
    "unknown_document": (404, "deck_not_found"),
    "deck_not_readable": (403, "deck_not_readable"),
    "deck_empty": (422, "deck_empty"),
}


def settle(client, response):
    """The response itself unless it filed a job; else the job's result as a 201, or its failure."""
    if response.status_code != 202:
        return response
    job = client.get(f"/v1/drafting-jobs/{response.json()['id']}").json()
    assert job["status"] in ("done", "failed"), job
    if job["status"] == "done":
        return SimpleNamespace(
            status_code=201, json=lambda: job["result"], text=json.dumps(job["result"]), job=job
        )
    status, code = FAILED[job["error"]["code"]]
    body = {"code": code}
    return SimpleNamespace(status_code=status, json=lambda: body, text=json.dumps(body), job=job)
