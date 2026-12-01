"""Tables for questions, final tests, test attempts, answers, and grades (ADR-0015, #104, #109).

Migration `0007` creates these tables, `final_test` adds the final test, and `practice_attempts`
the practice attempt; keep them in step.
A question belongs to a module and names its source by id into `knowledge`; core never joins to
knowledge. An attempt stores a snapshot of every question it drew, so a later edit never rewrites
what a learner answered (CNT-05). The proposals table lives in `course_tables`: kind `question`
targets a question.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Table,
    Text,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

learning_questions = Table(
    "learning_questions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("status", Text, nullable=False, server_default="draft"),  # 'draft' or 'approved'
    Column("origin", Text, nullable=False, server_default="human"),  # 'human' or 'ai'
    Column("type", Text, nullable=False),  # 'single', 'multi', or 'free_text'
    Column("critical", Boolean, nullable=False, server_default=false()),
    Column("tier", Text, nullable=False, server_default="CLS"),
    Column("level", SmallInteger),  # 1 remember, 2 understand, 3 apply; null when unset
    Column("text", JSONB, nullable=False),
    Column("explanation", JSONB, nullable=False),
    Column("options", JSONB),  # [{id, text, correct}], choice questions only
    Column("expected_points", JSONB),  # [{lv, en, weight}], free text only; no weight reads as 1
    Column("grader", Text, nullable=False, server_default="human"),
    Column("source_document_id", UUID(as_uuid=True), nullable=False),
    Column("source_version_id", UUID(as_uuid=True), nullable=False),
    Column("source_page", Integer, nullable=False),
    Column("topics", JSONB, nullable=False, server_default="[]"),
    Column("generation", JSONB),  # present when origin is 'ai'
    Column("ever_approved", Boolean, nullable=False, server_default=false()),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("approved_by", Text),
    Column("approved_at", DateTime(timezone=True)),
)

learning_final_tests = Table(
    "learning_final_tests",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # a course has at most one final test
    ),
    Column("pass_mark_percent", Integer, nullable=False),
    Column("max_attempts", Integer),  # null is unlimited
    # {mode: 'pick', question_ids: [...]} or {mode: 'random_per_module', per_module: [...]}
    Column("composition", JSONB, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

learning_test_attempts = Table(
    "learning_test_attempts",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # The module's `test_id`, or the final test's id; null for a practice attempt.
    Column("test_id", UUID(as_uuid=True)),
    # A graded attempt sets exactly one of `module_id` (a module test) and `final_test_id` (a
    # final test). A practice attempt (#225) sets `practice_course_id`, and `module_id` too when
    # it practises one module.
    Column(
        "module_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_modules.id", ondelete="CASCADE"),
    ),
    Column(
        "final_test_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_final_tests.id", ondelete="CASCADE"),
    ),
    Column(
        "practice_course_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_courses.id", ondelete="CASCADE"),
    ),
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False
    ),
    Column("number", Integer, nullable=False),
    Column("state", Text, nullable=False, server_default="open"),  # 'open' or 'submitted'
    Column("pass_mark_percent", Integer),  # fixed when the attempt starts; null in practice
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("submitted_at", DateTime(timezone=True)),
    Column("status", Text),  # 'final' or 'awaiting_review' once submitted
    Column("total", Integer),
    Column("correct", Integer),  # answers at full score
    Column("score", Numeric(9, 4)),  # the sum of the answers' scores; null while awaiting review
    Column("score_percent", Integer),  # `score` over `total`
    Column("passed", Boolean),
)

learning_attempt_questions = Table(
    "learning_attempt_questions",
    metadata,
    Column(
        "attempt_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_test_attempts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("question_id", UUID(as_uuid=True), primary_key=True),
    Column("position", Integer, nullable=False),
    Column("question_version", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),  # the question as the attempt drew it
    # Practice only: why the rule drew it ('weak_topic', 'your_level', or 'stretch').
    Column("reason", Text),
    # Practice only (#227): the hint steps taken before the answer, and what step 1 returned.
    Column("hints_used", JSONB, nullable=False, server_default="[]"),
    Column("hint_nudge", JSONB),
)

learning_answers = Table(
    "learning_answers",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "attempt_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_test_attempts.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("question_id", UUID(as_uuid=True), nullable=False),
    Column("question_version", Integer, nullable=False),
    Column("option_ids", JSONB),
    Column("answer_text", Text),
    Column("correct", Boolean),  # true only at score 1; null while the answer awaits a grade
    Column("score", Numeric(5, 4)),  # 0 to 1, of the current grade; null while it awaits one
    Column("grade_state", Text, nullable=False),  # 'graded' or 'pending' (free text, #105)
    # Why a pending answer waits: 'grader_human', 'ai_off', or 'ai_unverified'.
    Column("review_reason", Text),
    # The learner asked a human to review an AI grade; a human graded the answer (#106).
    Column("review_requested_at", DateTime(timezone=True)),
    # What the learner thinks is wrong with the correction (#234); read by the learner and by
    # the instructors of the learner's group, sent to no model, kept out of the audit log.
    Column("review_note", Text),
    Column("review_resolved_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

learning_grades = Table(
    "learning_grades",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "answer_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_answers.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("verdict", Text, nullable=False),  # 'correct' (score 1) or 'incorrect'
    Column("score", Numeric(5, 4), nullable=False),  # 0 to 1 (#233)
    Column("evaluated_by", Text, nullable=False),  # 'rule', 'ai', or 'human'
    Column("graded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("current", Boolean, nullable=False, server_default="true"),
    Column("supersedes", UUID(as_uuid=True)),
    # An AI grade (#105) always has these five; a human grade of a written answer has `points`.
    Column("reason", Text),
    Column("quote", Text),
    Column("source_page", Integer),
    # One boolean per expected point: what the model judged, or what the instructor did (#233).
    Column("points", JSONB),
    Column("generation", JSONB),  # model, model_version, provider, prompt_version, locality
    # A human grade (#106) always names the instructor; any other grade has neither field.
    Column("graded_by", Text),
    Column("comment", Text),
    # A human grade: false keeps the decision out of the confirmed examples (#235).
    Column("reuse", Boolean),
)

# An instructor's decision on one written answer, kept for the AI grader (`grade_examples`, #235).
learning_grade_examples = Table(
    "learning_grade_examples",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "question_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_questions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("question_version", Integer, nullable=False),
    # An answer has at most one example; the example goes when the answer goes.
    Column(
        "answer_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_answers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    ),
    Column("answer_text", Text, nullable=False),
    Column("expected_points", JSONB, nullable=False),  # the points the decision judged
    Column("points", JSONB, nullable=False),  # one boolean per expected point
    Column("score", Numeric(5, 4), nullable=False),
    Column("verdict", Text, nullable=False),
    Column("classification", Text, nullable=False),  # 'public' (demo account) or 'restricted'
    Column("graded_by", Text, nullable=False),
    Column("grade_id", UUID(as_uuid=True), nullable=False),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
)
