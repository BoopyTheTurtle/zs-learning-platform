"""The background work of the integration services (spec #216): scores that wait in the outbox
(#260), the rosters of the platform's courses (#261), and xAPI statements (#263).

Core had no background work before this. The worker is a small loop inside the core process: it
starts with the app when a platform is registered and `CORE_LTI_WORKER_INTERVAL_S` is above 0,
and every interval it runs one pass in a thread, so it holds up no request. A pass opens its own
short transactions and holds none while it calls a platform.

An operator runs one pass by hand, for example after a platform came back:

    uv run python -m app.lti_worker            # every kind of work, once
    uv run python -m app.lti_worker grades     # only the scores that are due
    uv run python -m app.lti_worker rosters --every   # read every course's roster now

Tests call `run_once` with the platform emulator in place of the HTTP seam; the loop never runs
in a test.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging

from sqlalchemy import Engine

from app import lti_grades, lti_roster, lti_services, xapi
from app.config import Settings, get_settings
from app.db import get_engine
from app.lti_services import PlatformHttp

log = logging.getLogger(__name__)

KINDS = ("grades", "rosters", "xapi")


def run_once(
    engine: Engine,
    settings: Settings,
    http: PlatformHttp,
    kinds: tuple[str, ...] = KINDS,
    every_roster: bool = False,
) -> dict[str, dict[str, int]]:
    """One pass: what was done, as counts per kind of work. `every_roster` syncs every course,
    not only those that are due."""
    done: dict[str, dict[str, int]] = {}
    if "grades" in kinds:
        done["grades"] = lti_grades.send_due(engine, settings, http)
    if "rosters" in kinds:
        done["rosters"] = lti_roster.sync_due(engine, settings, http, every=every_roster)
    if "xapi" in kinds and xapi.enabled(settings):  # a pass without a store reports no xapi
        done["xapi"] = xapi.send_due(engine, settings, http)
    return done


def should_run(settings: Settings) -> bool:
    """The loop runs only where a platform is registered or a record store is configured, and
    the interval is not 0."""
    work = bool(settings.lti_registrations) or xapi.enabled(settings)
    return work and settings.lti_worker_interval_s > 0


async def run_forever(engine: Engine, settings: Settings, http: PlatformHttp) -> None:
    while True:
        await asyncio.sleep(settings.lti_worker_interval_s)
        try:
            done = await asyncio.to_thread(run_once, engine, settings, http)
            if any(count for counts in done.values() for count in counts.values()):
                log.info("LTI worker: %s", json.dumps(done))
        except Exception:  # one bad pass must not end the loop
            log.exception("LTI worker pass failed")


def start(settings: Settings) -> asyncio.Task | None:
    """Start the loop on the running event loop, or return None where it should not run."""
    if not should_run(settings):
        return None
    return asyncio.create_task(run_forever(get_engine(), settings, lti_services.send))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.lti_worker", description=__doc__)
    parser.add_argument("kinds", nargs="*", choices=KINDS, help="what to do; default: all")
    parser.add_argument(
        "--every", action="store_true", help="sync every course's roster, not only those due"
    )
    args = parser.parse_args(argv)
    kinds = tuple(args.kinds) or KINDS
    done = run_once(get_engine(), get_settings(), lti_services.send, kinds, args.every)
    print(json.dumps(done))


if __name__ == "__main__":
    main()
