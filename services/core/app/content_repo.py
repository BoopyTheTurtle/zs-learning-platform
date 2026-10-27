"""Read path for course content. The only place learners' queries touch content tables.

Every query filters on `current` and `approved`, and requires each parent (topic, module,
course) to be current and approved too. A draft, a retired item, or an item under a draft
parent therefore never reaches a learner (CNT-03).
"""

from typing import Any

from sqlalchemy import Connection, Table, and_, select, tuple_

from app import content_tables as T


def _served(table: Table):
    return and_(table.c.current, table.c.status == "approved")


def list_courses(conn: Connection) -> list[dict[str, Any]]:
    """Approved courses with their approved modules, topics, and lessons."""
    courses = conn.execute(
        select(T.courses).where(_served(T.courses)).order_by(T.courses.c.id)
    ).mappings()
    result = []
    for course in courses:
        modules = []
        mods = conn.execute(
            select(T.modules)
            .where(_served(T.modules), T.modules.c.course_id == course["id"])
            .order_by(T.modules.c.id)
        ).mappings()
        for module in mods:
            topics = []
            tops = conn.execute(
                select(T.topics)
                .where(_served(T.topics), T.topics.c.module_id == module["id"])
                .order_by(T.topics.c.id)
            ).mappings()
            for topic in tops:
                lessons = conn.execute(
                    select(T.lessons.c.id, T.lessons.c.version, T.lessons.c.title)
                    .where(
                        _served(T.lessons),
                        T.lessons.c.topic_id == topic["id"],
                        T.lessons.c.module_id == module["id"],
                    )
                    .order_by(T.lessons.c.id)
                ).mappings()
                topics.append(
                    {
                        "id": topic["id"],
                        "title": topic["title"],
                        "lessons": [
                            {"id": r["id"], "version": r["version"], "title": r["title"]}
                            for r in lessons
                        ],
                    }
                )
            modules.append({"id": module["id"], "title": module["title"], "topics": topics})
        result.append(
            {
                "id": course["id"],
                "title": course["title"],
                "safety_critical": course["safety_critical"],
                "modules": modules,
            }
        )
    return result


def get_lesson(conn: Connection, lesson_id: str, lang: str) -> dict[str, Any] | None:
    """One approved lesson in one language, or None if it is unknown or not served."""
    row = (
        conn.execute(
            select(
                T.lessons,
                T.topics.c.title.label("topic_title"),
                T.modules.c.title.label("module_title"),
                T.modules.c.course_id.label("course_id"),
                T.courses.c.title.label("course_title"),
            )
            .select_from(
                T.lessons.join(
                    T.topics,
                    and_(
                        T.topics.c.id == T.lessons.c.topic_id,
                        T.topics.c.module_id == T.lessons.c.module_id,
                        _served(T.topics),
                    ),
                )
                .join(T.modules, and_(T.modules.c.id == T.lessons.c.module_id, _served(T.modules)))
                .join(T.courses, and_(T.courses.c.id == T.modules.c.course_id, _served(T.courses)))
            )
            .where(_served(T.lessons), T.lessons.c.id == lesson_id)
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    blocks = row["blocks"][lang]
    picture = blocks["picture"]
    return {
        "id": row["id"],
        "version": row["version"],
        "lang": lang,
        "title": row["title"][lang],
        "tier": row["tier"],
        "course": {"id": row["course_id"], "title": row["course_title"][lang]},
        "module": {"id": row["module_id"], "title": row["module_title"][lang]},
        "topic": {"id": row["topic_id"], "title": row["topic_title"][lang]},
        "blocks": {
            **blocks,
            "picture": {"path": f"{row['module_id']}/{picture['path']}", "alt": picture["alt"]},
        },
        "source": row["source"],
    }


def approved_questions(conn: Connection, lesson_id: str) -> list[dict[str, Any]]:
    """Approved questions of an approved lesson. Quiz tickets build on this."""
    lesson = conn.execute(
        select(T.lessons.c.id).where(_served(T.lessons), T.lessons.c.id == lesson_id)
    ).first()
    if lesson is None:
        return []
    rows = conn.execute(
        select(T.questions)
        .where(_served(T.questions), T.questions.c.lesson_id == lesson_id)
        .order_by(T.questions.c.id)
    ).mappings()
    return [dict(r) for r in rows]


def lesson_sort_key(lesson_id: str) -> tuple[int, int]:
    """Lessons run 1.1, 1.2, ..., 1.10: compare the numbers, not the text."""
    major, _, minor = lesson_id.partition(".")
    return int(major), int(minor)


def served_lessons(conn: Connection) -> list[dict[str, Any]]:
    """Every lesson a learner may see, in module and lesson order (LRN-09: the next lesson)."""
    rows = conn.execute(
        select(
            T.lessons.c.id,
            T.lessons.c.version,
            T.lessons.c.module_id,
            T.lessons.c.title,
        )
        .select_from(
            T.lessons.join(
                T.topics,
                and_(
                    T.topics.c.id == T.lessons.c.topic_id,
                    T.topics.c.module_id == T.lessons.c.module_id,
                    _served(T.topics),
                ),
            )
            .join(T.modules, and_(T.modules.c.id == T.lessons.c.module_id, _served(T.modules)))
            .join(T.courses, and_(T.courses.c.id == T.modules.c.course_id, _served(T.courses)))
        )
        .where(_served(T.lessons))
    ).mappings()
    lessons = [dict(r) for r in rows]
    lessons.sort(key=lambda r: (r["module_id"], lesson_sort_key(r["id"])))
    return lessons


def questions_by_version(
    conn: Connection, refs: list[tuple[str, int]]
) -> dict[tuple[str, int], dict[str, Any]]:
    """Approved question rows by (id, version), current or not.

    An attempt grades against the version it served, so an edit made meanwhile changes nothing
    (CNT-05). Only approved versions come back.
    """
    if not refs:
        return {}
    rows = conn.execute(
        select(T.questions).where(
            tuple_(T.questions.c.id, T.questions.c.version).in_(refs),
            T.questions.c.status == "approved",
        )
    ).mappings()
    return {(r["id"], r["version"]): dict(r) for r in rows}


def picture_is_served(conn: Connection, module_id: str, path: str) -> bool:
    """True when a served lesson of the module, or a served question of one, names `path`."""
    lesson_pic = T.lessons.c.blocks["lv"]["picture"]["path"].astext == path
    in_lesson = conn.execute(
        select(T.lessons.c.id).where(
            _served(T.lessons), T.lessons.c.module_id == module_id, lesson_pic
        )
    ).first()
    if in_lesson is not None:
        return True
    served_ids = {r["id"] for r in served_lessons(conn) if r["module_id"] == module_id}
    if not served_ids:
        return False
    return (
        conn.execute(
            select(T.questions.c.id).where(
                _served(T.questions),
                T.questions.c.lesson_id.in_(served_ids),
                T.questions.c.image == path,
            )
        ).first()
        is not None
    )
