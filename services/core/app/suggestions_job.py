"""The job that raises suggestions (#248, ANA-03). No model takes part: it applies the rules of
`app.suggestions_service` to the numbers and to knowledge's refusal counts.

It runs as a small loop inside the core process every `CORE_SUGGESTION_JOB_INTERVAL_S` seconds
(0 turns it off). An operator runs one pass by hand:

    uv run python -m app.suggestions_job

Tests call `run_once` with a fake of knowledge's gaps; the loop never runs in a test.
"""

import argparse
import asyncio
import json
import logging
import time
from typing import Protocol

import httpx
import jwt
from sqlalchemy import Engine

from app import suggestions_service
from app.config import Settings, get_settings
from app.db import get_engine

log = logging.getLogger(__name__)


class Gaps(Protocol):
    def refusals(self, settings: Settings) -> list[dict]:
        """Knowledge's `RefusalGaps.topics`; an empty list when knowledge cannot say."""


class HttpGaps:
    """Knowledge's `GET /v1/gaps/refusals`, read as `service:core` (audience `knowledge.gaps`).
    Counts only come back. Where knowledge does not serve it yet or does not answer, the job
    raises no topic suggestion and the question suggestions go on."""

    def refusals(self, settings: Settings) -> list[dict]:
        now = int(time.time())
        token = jwt.encode(
            {
                "sub": "service:core",
                "roles": ["service"],
                "aud": "knowledge.gaps",
                "iat": now,
                "exp": now + 300,
            },
            settings.jwt_secret,
            algorithm="HS256",
        )
        since = time.gmtime(now - settings.suggestion_topic_window_days * 86400)
        try:
            response = httpx.get(
                settings.knowledge_url.rstrip("/") + "/v1/gaps/refusals",
                params=[
                    ("since", time.strftime("%Y-%m-%dT%H:%M:%SZ", since)),
                    ("reason", "off_topic"),
                    ("reason", "no_source"),
                    ("min_count", str(settings.suggestion_topic_min_refusals)),
                    ("limit", "200"),
                ],
                headers={"Authorization": f"Bearer {token}"},
                timeout=settings.knowledge_timeout_s,
            )
            if response.status_code != 200:
                log.info("knowledge answered %s for the refusal gaps", response.status_code)
                return []
            return response.json()["topics"]
        except (httpx.HTTPError, ValueError, KeyError):
            log.warning("knowledge's refusal gaps are unavailable")
            return []


def run_once(engine: Engine, settings: Settings, gaps: Gaps) -> dict[str, int]:
    """One pass: the suggestions raised, per kind. The call to knowledge holds no transaction."""
    topics = gaps.refusals(settings)
    with engine.begin() as conn:
        return suggestions_service.raise_suggestions(conn, settings, topics)


async def run_forever(engine: Engine, settings: Settings, gaps: Gaps) -> None:
    while True:
        try:
            done = await asyncio.to_thread(run_once, engine, settings, gaps)
            if any(done.values()):
                log.info("suggestions raised: %s", json.dumps(done))
        except Exception:  # one bad pass must not end the loop
            log.exception("suggestion job pass failed")
        await asyncio.sleep(settings.suggestion_job_interval_s)


def start(settings: Settings) -> asyncio.Task | None:
    if settings.suggestion_job_interval_s <= 0:
        return None
    return asyncio.create_task(run_forever(get_engine(), settings, HttpGaps()))


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(prog="python -m app.suggestions_job", description=__doc__).parse_args(
        argv
    )
    print(json.dumps(run_once(get_engine(), get_settings(), HttpGaps())))


if __name__ == "__main__":
    main()
