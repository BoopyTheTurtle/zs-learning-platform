"""Grade return to an LTI platform's gradebook (#260, spec #216; Assignment and Grade Services 2.0).

Three steps, each small:

- `remember_line_item` runs inside a launch. It keeps the grade-service endpoint the launch
  named for its resource link, when the link opens one of our tests.
- `queue_for_attempt` runs inside the transaction that scores an attempt. It writes a row to
  the outbox `lti_grade_posts` and calls nobody, so a platform that is down never blocks a
  learner's submit or an instructor's grade.
- `send_due` is the worker's step (`app.lti_worker`). It posts the scores that are due, outside
  any request, and retries a failed post with a growing wait until it gives up.

A post states a result: a percent of 100 and whether a human grade is still awaited. It names
the learner by the platform's own subject and carries no name, no answer, and no ID of ours
(ADR-0012). It certifies no competence (LRN-13).
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from sqlalchemy import Connection, Engine, Row, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app import audit, lti_services
from app.config import Settings
from app.course_tables import learning_modules
from app.lti_config import Registration
from app.lti_services import HostNotAllowed, PlatformHttp, PlatformUnreachable, TokenRefused
from app.lti_tables import lti_grade_posts, lti_identities, lti_line_items
from app.models import memberships
from app.question_tables import learning_final_tests, learning_test_attempts

log = logging.getLogger(__name__)

AGS = "https://purl.imsglobal.org/spec/lti-ags/"
ENDPOINT_CLAIM = AGS + "claim/endpoint"
SCOPE_SCORE = AGS + "scope/score"
SCOPE_LINEITEM = AGS + "scope/lineitem"
SCORE_TYPE = "application/vnd.ims.lis.v1.score+json"
LINEITEM_TYPE = "application/vnd.ims.lis.v2.lineitem+json"
LINEITEMS_TYPE = "application/vnd.ims.lis.v2.lineitemcontainer+json"

SCORE_MAXIMUM = 100
MAX_ID_LENGTH = 255
MAX_SCOPES = 20
AUDIT_ACTOR = "service:core"
BATCH = 50
# The wait after the first, second, ... failed try. A later try waits as long as the last.
BACKOFF_S = (60, 300, 900, 3600, 14400)
# A claimed post is hidden this long, so a second worker does not send it while the first does.
CLAIM_S = 600


# --- at a launch -----------------------------------------------------------------------------


def _test_of_target(conn: Connection, target: dict[str, str]) -> uuid.UUID | None:
    """The test a link opens: a module's test or a course's final test. None for other pages."""
    if target["target"] == "module_test":
        return conn.execute(
            select(learning_modules.c.test_id).where(learning_modules.c.id == target["module_id"])
        ).scalar_one_or_none()
    if target["target"] == "final_test":
        return conn.execute(
            select(learning_final_tests.c.id).where(
                learning_final_tests.c.course_id == target["course_id"]
            )
        ).scalar_one_or_none()
    return None


def remember_line_item(
    conn: Connection,
    registration: Registration,
    claim: Any,
    link_id: Any,
    target: dict[str, str],
    group_id: str | None,
) -> None:
    """Keep the grade service of this launch's resource link, when the link opens a test.

    A claim whose endpoint is on a host outside the registration is refused whole and audited:
    core will not post a score there. The launch itself goes on."""
    if not isinstance(claim, dict) or not isinstance(link_id, str):
        return
    if not 0 < len(link_id) <= MAX_ID_LENGTH:
        return
    scopes = claim.get("scope")
    scopes = [s for s in scopes if isinstance(s, str)] if isinstance(scopes, list) else []
    urls = {key: claim.get(key) for key in ("lineitems", "lineitem")}
    if SCOPE_SCORE not in scopes or len(scopes) > MAX_SCOPES or not any(urls.values()):
        return  # nothing core could post to
    if any(url and not lti_services.is_allowed(registration, url) for url in urls.values()):
        audit.append(
            conn,
            AUDIT_ACTOR,
            "lti.service_refused",
            registration.id,
            {"service": "ags", "code": "lti_service_host"},
        )
        return
    test_id = _test_of_target(conn, target)
    if test_id is None:
        return
    values = {
        "group_id": group_id,
        "lineitems_url": urls["lineitems"],
        "lineitem_url": urls["lineitem"],
        "scopes": scopes,
    }
    conn.execute(
        pg_insert(lti_line_items)
        .values(
            id=uuid.uuid4(),
            registration_id=registration.id,
            resource_link_id=link_id,
            test_id=test_id,
            **values,
        )
        .on_conflict_do_update(
            constraint="uq_lti_line_items_link_test",
            # A launch that names only the list keeps the line item core found earlier.
            set_={
                **values,
                "lineitem_url": func.coalesce(urls["lineitem"], lti_line_items.c.lineitem_url),
                "updated_at": func.now(),
            },
        )
    )


# --- when an attempt is scored ---------------------------------------------------------------


def queue_for_attempt(conn: Connection, attempt: Row) -> None:
    """Queue the attempt's score for the platform's gradebook. Call it after every rescore.

    It queues only for a submitted attempt at a module test or a final test, by a learner who
    came from a platform, on a test that a link of the learner's own platform course opens with
    a grade service. A practice attempt names no test and queues nothing. A score equal to the
    one already queued or sent queues nothing, so an attempt posts once per score."""
    if attempt.test_id is None or getattr(attempt, "practice_course_id", None) is not None:
        return
    identity = conn.execute(
        select(lti_identities.c.registration_id).where(
            lti_identities.c.user_id == attempt.learner_id
        )
    ).first()
    if identity is None:
        return
    items = conn.execute(
        select(lti_line_items.c.id, lti_line_items.c.group_id)
        .join(memberships, memberships.c.group_id == lti_line_items.c.group_id)
        .where(
            lti_line_items.c.test_id == attempt.test_id,
            lti_line_items.c.registration_id == identity.registration_id,
            memberships.c.user_id == attempt.learner_id,
            memberships.c.member_role == "learner",
        )
        .order_by(lti_line_items.c.id)
    ).all()
    if not items:
        return
    scored = conn.execute(
        select(learning_test_attempts.c.status, learning_test_attempts.c.score_percent).where(
            learning_test_attempts.c.id == attempt.id
        )
    ).one()
    if scored.status is None:
        return  # not submitted
    final = scored.status == "final"
    score = scored.score_percent if final else None
    progress = "FullyGraded" if final else "Pending"
    for item in items:
        latest = conn.execute(
            select(lti_grade_posts)
            .where(
                lti_grade_posts.c.attempt_id == attempt.id,
                lti_grade_posts.c.line_item_id == item.id,
            )
            .order_by(lti_grade_posts.c.created_at.desc(), lti_grade_posts.c.id)
            .limit(1)
            .with_for_update()
        ).first()
        same = latest is not None and (latest.score_percent, latest.grading_progress) == (
            score,
            progress,
        )
        if same and latest.state != "failed":
            continue
        if latest is not None and latest.state == "pending":
            # Not sent yet: the waiting post takes the newer score, and its tries start again.
            conn.execute(
                update(lti_grade_posts)
                .where(lti_grade_posts.c.id == latest.id)
                .values(
                    score_percent=score,
                    grading_progress=progress,
                    revision=latest.revision + 1,
                    tries=0,
                    next_try_at=func.now(),
                    last_error=None,
                )
            )
            continue
        conn.execute(
            insert(lti_grade_posts).values(
                id=uuid.uuid4(),
                line_item_id=item.id,
                attempt_id=attempt.id,
                test_id=attempt.test_id,
                learner_id=attempt.learner_id,
                group_id=item.group_id,
                score_percent=score,
                grading_progress=progress,
                # After the row it follows, whatever the clock of this transaction says.
                created_at=func.clock_timestamp(),
            )
        )


# --- the worker's step -----------------------------------------------------------------------


class _Failed(Exception):
    """One try failed. `code` is a value of the contract's `last_error`."""

    def __init__(self, code: str, final: bool = False) -> None:
        super().__init__(code)
        self.code, self.final = code, final


def _scores_url(line_item: str) -> str:
    """`<line item>/scores`, in front of the line item's query when it has one."""
    parts = urlsplit(line_item)
    return urlunsplit(parts._replace(path=parts.path.rstrip("/") + "/scores"))


def _label(conn: Connection, test_id: uuid.UUID) -> str:
    title = conn.execute(
        select(learning_modules.c.title).where(learning_modules.c.test_id == test_id)
    ).scalar_one_or_none()
    name = (title.get("lv") or title.get("en") or "") if isinstance(title, dict) else ""
    return f"{name}: tests"[:200] if name else "Noslēguma tests"


def _checked(reply: lti_services.Reply) -> lti_services.Reply:
    """Turn a platform's refusal into its code. The platform's own words are dropped."""
    if 200 <= reply.status < 300:
        return reply
    if reply.status in (401, 403):
        raise _Failed("token_refused")
    if reply.status == 404:
        raise _Failed("line_item_missing")
    if reply.status >= 500:
        raise _Failed("platform_unreachable")
    raise _Failed("score_refused")


def _line_item_url(
    engine: Engine,
    settings: Settings,
    registration: Registration,
    http: PlatformHttp,
    item: Row,
) -> str:
    """The line item of the link: the one the launch named, or the one core finds in the
    platform's list by the resource link, or a new one core adds to that list."""
    if item.lineitem_url:
        return item.lineitem_url
    if not item.lineitems_url or SCOPE_LINEITEM not in item.scopes:
        raise _Failed("line_item_missing", final=True)
    scopes = [SCOPE_LINEITEM]
    separator = "&" if "?" in item.lineitems_url else "?"
    listing = item.lineitems_url + separator + "resource_link_id=" + quote(item.resource_link_id)
    found = _checked(
        lti_services.call(
            settings, registration, http, "GET", listing, scopes, headers={"Accept": LINEITEMS_TYPE}
        )
    ).body
    first = found[0] if isinstance(found, list) and found else None
    if first is None:
        with engine.connect() as conn:
            label = _label(conn, item.test_id)
        first = _checked(
            lti_services.call(
                settings,
                registration,
                http,
                "POST",
                item.lineitems_url,
                scopes,
                headers={"Content-Type": LINEITEM_TYPE, "Accept": LINEITEM_TYPE},
                body={
                    "scoreMaximum": SCORE_MAXIMUM,
                    "label": label,
                    "resourceLinkId": item.resource_link_id,
                },
            )
        ).body
    url = first.get("id") if isinstance(first, dict) else None
    if not lti_services.is_allowed(registration, url):  # the platform's answer is checked too
        raise _Failed("line_item_missing", final=True)
    with engine.begin() as conn:
        conn.execute(
            update(lti_line_items).where(lti_line_items.c.id == item.id).values(lineitem_url=url)
        )
    return url


def _send_one(
    engine: Engine, settings: Settings, http: PlatformHttp, post: Row, now: dt.datetime
) -> Registration:
    """Post one score. Returns the registration on success and raises `_Failed` otherwise."""
    with engine.connect() as conn:
        item = conn.execute(
            select(lti_line_items).where(lti_line_items.c.id == post.line_item_id)
        ).first()
        subject = conn.execute(
            select(lti_identities.c.subject).where(lti_identities.c.user_id == post.learner_id)
        ).scalar_one_or_none()
    registration = next(
        (r for r in settings.lti_registrations if item and r.id == item.registration_id), None
    )
    if item is None or subject is None or registration is None:
        raise _Failed("line_item_missing", final=True)
    try:
        line_item = _line_item_url(engine, settings, registration, http, item)
        score: dict[str, Any] = {
            "userId": subject,
            "activityProgress": "Completed",
            "gradingProgress": post.grading_progress,
            "timestamp": now.isoformat(timespec="microseconds"),
        }
        if post.score_percent is not None:
            score |= {"scoreGiven": post.score_percent, "scoreMaximum": SCORE_MAXIMUM}
        _checked(
            lti_services.call(
                settings,
                registration,
                http,
                "POST",
                _scores_url(line_item),
                [SCOPE_SCORE],
                headers={"Content-Type": SCORE_TYPE},
                body=score,
            )
        )
    except HostNotAllowed as exc:
        raise _Failed("line_item_missing", final=True) from exc
    except TokenRefused as exc:
        raise _Failed("token_refused") from exc
    except PlatformUnreachable as exc:
        raise _Failed("platform_unreachable") from exc
    return registration


def send_due(
    engine: Engine, settings: Settings, http: PlatformHttp, now: dt.datetime | None = None
) -> dict[str, int]:
    """Send the scores that are due and return how many were sent, will retry, or failed.

    No transaction is open while a platform is called. One transaction claims the due posts and
    counts the try; one per post records how it went, with the audit entry of a sent score."""
    now = now or dt.datetime.now(dt.UTC)
    posts = lti_grade_posts
    due = (
        select(posts.c.id)
        .where(posts.c.state == "pending", posts.c.next_try_at <= now)
        .order_by(posts.c.next_try_at, posts.c.created_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    with engine.begin() as conn:
        claimed = conn.execute(
            update(posts)
            .where(posts.c.id.in_(due))
            .values(
                tries=posts.c.tries + 1,
                last_tried_at=now,
                next_try_at=now + dt.timedelta(seconds=CLAIM_S),
            )
            .returning(posts)
        ).all()
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for post in sorted(claimed, key=lambda row: row.created_at):
        # A post that took a newer score meanwhile has another revision: it stays as queued.
        mine = (posts.c.id == post.id) & (posts.c.revision == post.revision)
        try:
            registration = _send_one(engine, settings, http, post, now)
        except _Failed as failure:
            gave_up = failure.final or post.tries >= settings.lti_grade_max_tries
            wait = BACKOFF_S[min(post.tries, len(BACKOFF_S)) - 1]
            with engine.begin() as conn:
                conn.execute(
                    update(posts)
                    .where(mine)
                    .values(
                        state="failed" if gave_up else "pending",
                        last_error=failure.code,
                        next_try_at=now + dt.timedelta(seconds=wait),
                    )
                )
            counts["failed" if gave_up else "retry"] += 1
            log.warning("LTI score post %s: %s (try %s)", post.id, failure.code, post.tries)
            continue
        with engine.begin() as conn:
            conn.execute(
                update(posts).where(mine).values(state="sent", sent_at=now, last_error=None)
            )
            audit.append(
                conn,
                AUDIT_ACTOR,
                "lti.score",
                f"attempt/{post.attempt_id}",
                {
                    "registration": registration.id,
                    "learner_id": post.learner_id,
                    "test_id": str(post.test_id),
                    "score_percent": post.score_percent,
                    "grading_progress": post.grading_progress,
                },
            )
        counts["sent"] += 1
    return counts


# --- the instructor's view -------------------------------------------------------------------


def posts_of_group(conn: Connection, group_id: str, state: str | None, limit: int) -> list[dict]:
    """The contract's `LtiGradePost` list of one group, newest first."""
    query = select(lti_grade_posts).where(lti_grade_posts.c.group_id == group_id)
    if state is not None:
        query = query.where(lti_grade_posts.c.state == state)
    rows = conn.execute(
        query.order_by(lti_grade_posts.c.created_at.desc(), lti_grade_posts.c.id).limit(limit)
    )
    return [
        {
            "id": str(row.id),
            "attempt_id": str(row.attempt_id),
            "test_id": str(row.test_id),
            "learner_id": row.learner_id,
            "score_percent": row.score_percent,
            "grading_progress": row.grading_progress,
            "state": row.state,
            "tries": row.tries,
            "last_tried_at": row.last_tried_at.isoformat() if row.last_tried_at else None,
            "last_error": row.last_error,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
