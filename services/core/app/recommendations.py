"""Weak topics (rule R7) and the two recommendation outputs built from them (LRN-03, LRN-04).

The answers come from the learner's module test and final test attempts in the database courses
(ADR-0015). `app.course_answers` holds the counting rules: which answers count, by which grade,
for which module, and under which topic. A topic joins the weak list once the learner answered
questions on it wrongly `threshold` times (spec 7: "missed twice or more";
`CORE_WEAK_TOPIC_MISSES`). The list reads the stored answers, so it is current the moment an
attempt is submitted.

Scope (SEC-19). Only published courses assigned to a group the learner belongs to count, so
every module named is one the learner may open. An instructor's view is narrower: only the
groups they share with the learner (`LearnerScope.group_ids`), as for course progress.

Each weak topic names the modules whose questions the learner missed on it: most misses on the
topic first, then by course ID, then by position. The first is the recommended module.

Two outputs come from one list and stay separate (LRN-04): a suggestion for the learner and a flag
for the instructor. Both are data only. Nothing here writes, and nothing changes a learning
path: the third output, automatic sequence change, does not ship.

Transition (#171): the web still reads the deprecated `lessons` and `review_lessons`, so they
stay until the web moves and #183 removes them. They are empty: a database course has no lesson
of the retired model to name, and the web handles an empty list.
"""

import datetime as dt
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Row, select

from app import course_answers
from app.course_answers import TopicTally
from app.models import memberships
from app.visibility import LearnerScope


def _course_ids(conn: Connection, scope: LearnerScope) -> list[UUID]:
    """The published courses of the learner's groups, within the groups the caller may see."""
    group_ids = set(
        conn.execute(
            select(memberships.c.group_id).where(
                memberships.c.user_id == scope.learner_id,
                memberships.c.member_role == "learner",
            )
        ).scalars()
    )
    if scope.group_ids is not None:
        group_ids &= scope.group_ids
    return [c.id for c in course_answers.published_courses(conn, sorted(group_ids))]


def _weak_topics(conn: Connection, scope: LearnerScope, threshold: int) -> list[TopicTally]:
    """The learner's weak list: most misses first, then by topic."""
    tallies = course_answers.topic_tallies(conn, [scope.learner_id], _course_ids(conn, scope))
    return course_answers.weak(tallies.get(scope.learner_id, []), threshold)


def _module_refs(misses: dict[UUID, int], modules: dict[UUID, Row], lang: str) -> list[dict]:
    """The modules as `ModuleRef`: most misses first, then by course ID, then by position."""
    ordered = sorted(
        (modules[i] for i in misses),
        key=lambda m: (-misses[m.id], str(m.course_id), m.position),
    )
    return [course_answers.module_ref(m, lang) for m in ordered]


def _topic(w: TopicTally, modules: dict[UUID, Row], lang: str) -> dict[str, Any]:
    """What both outputs say about one weak topic."""
    refs = _module_refs(w.modules, modules, lang)
    return {
        "topic": w.topic,
        "title": course_answers.topic_title(w.topic),
        "misses": w.misses,
        "answers": w.answers,
        "modules": refs,
        "recommended_module": refs[0],
        "lessons": [],  # deprecated; see the module docstring
    }


def _named_modules(conn: Connection, weak: list[TopicTally]) -> dict[UUID, Row]:
    return course_answers.modules_by_id(conn, list({i for w in weak for i in w.modules}))


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def for_learner(conn: Connection, scope: LearnerScope, threshold: int, lang: str) -> dict[str, Any]:
    """Output 1: what the learner may do about their weak topics. A suggestion only."""
    weak = _weak_topics(conn, scope, threshold)
    modules = _named_modules(conn, weak)
    per_module: dict[UUID, int] = {}
    for w in weak:
        for module_id, misses in w.modules.items():
            per_module[module_id] = per_module.get(module_id, 0) + misses
    return {
        "audience": "learner",
        "effect": "suggestion_only",
        "learner_id": scope.learner_id,
        "generated_at": _now(),
        "threshold": threshold,
        "weak_topics": [_topic(w, modules, lang) for w in weak],
        "review_modules": _module_refs(per_module, modules, lang),
        "review_lessons": [],  # deprecated; see the module docstring
        "automatic_sequence_change": "off",
    }


def for_instructor(
    conn: Connection, scope: LearnerScope, threshold: int, lang: str
) -> dict[str, Any]:
    """Output 2: a flag for the instructor, who decides. It carries what a decision needs."""
    weak = _weak_topics(conn, scope, threshold)
    modules = _named_modules(conn, weak)
    return {
        "audience": "instructor",
        "effect": "flag_for_review",
        "learner_id": scope.learner_id,
        "generated_at": _now(),
        "threshold": threshold,
        "flags": [
            {"kind": "weak_topic", **_topic(w, modules, lang), "critical_misses": w.critical_misses}
            for w in weak
        ],
        "automatic_sequence_change": "off",
    }
