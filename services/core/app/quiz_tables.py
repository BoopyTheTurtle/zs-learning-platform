"""Tables for lesson test attempts, answers, and progress (LRN-09, LRN-11, CNT-05).

No column holds a name: a learner is the pseudonymous ID from `users` (ADR-0012). Migration
`0004` creates these tables; keep the two in step.

- `quiz_attempts`: one row per attempt, with the lesson version and the rule settings in force.
- `quiz_answers`: one row per question of an attempt, created when the attempt opens and filled
  when it is submitted. It names the question version served, so an edit to the content never
  changes what an old answer points at (CNT-05). The composite foreign keys enforce that.
- `lesson_progress`: one row per learner and lesson once the learner starts a test.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

quiz_attempts = Table(
    "quiz_attempts",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False
    ),
    Column("lesson_id", Text, nullable=False),
    Column("lesson_version", Integer, nullable=False),
    Column("kind", Text, nullable=False),  # 'first' or 'retry'
    Column("number", Integer, nullable=False),  # 1, 2, ... per learner and lesson
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("submitted_at", DateTime(timezone=True)),
    Column("correct_count", Integer),
    Column("total_count", Integer),
    Column("critical_missed", Integer),
    Column("passed", Boolean),
    Column("rules", JSONB, nullable=False),  # the settings this attempt was graded with
    # Pairs this attempt with the failed one it repeats; null on a first attempt.
    Column("retry_of", UUID(as_uuid=True)),
    ForeignKeyConstraint(
        ["lesson_id", "lesson_version"], [f"{SCHEMA}.lessons.id", f"{SCHEMA}.lessons.version"]
    ),
)

quiz_answers = Table(
    "quiz_answers",
    metadata,
    Column(
        "attempt_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.quiz_attempts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("question_id", Text, primary_key=True),
    Column("position", Integer, nullable=False),
    Column("learner_id", Text, nullable=False),
    Column("lesson_id", Text, nullable=False),
    Column("lesson_version", Integer, nullable=False),
    Column("question_version", Integer, nullable=False),
    Column("submitted_answer", JSONB),  # null until submitted, and when left unanswered
    Column("is_correct", Boolean),
    Column("answered_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["question_id", "question_version"],
        [f"{SCHEMA}.questions.id", f"{SCHEMA}.questions.version"],
    ),
    ForeignKeyConstraint(
        ["lesson_id", "lesson_version"], [f"{SCHEMA}.lessons.id", f"{SCHEMA}.lessons.version"]
    ),
)

lesson_progress = Table(
    "lesson_progress",
    metadata,
    Column(
        "learner_id",
        Text,
        ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("lesson_id", Text, primary_key=True),
    Column("status", Text, nullable=False),  # 'in_progress' or 'passed'; no row = not started
    Column("attempts", Integer, nullable=False, server_default="0"),  # submitted attempts
    Column("last_score_percent", Integer),
    Column("passed_at", DateTime(timezone=True)),
    Column("passed_lesson_version", Integer),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
