"""`core_app` gets its rights table by table (SEC-25, NFR-09, #189).

`core_owner` owns the schema and runs the migrations; `core_app` serves and owns nothing. This
revision grants `core_app` what each table needs: `SELECT` and `INSERT` on `audit_log`, so the
running service appends and reads entries and can change none, and row rights on every other
table. It grants no `TRUNCATE` and nothing on `alembic_version`. `audit.append` sets `seq`
itself, so the sequence stays closed too.

No default privilege exists. A later revision that adds a table grants its rights in the same
file.

On a database built before the split, `core_app` still owns these tables and the grants change
nothing; the upgrade script (#190) moves the ownership.

Revision ID: core_app_grants
Revises: module_outcomes
Create Date: 2026-11-30 12:11
"""

from alembic import op

revision = "core_app_grants"
down_revision = "module_outcomes"
branch_labels = None
depends_on = None

SCHEMA = "core"
APP_ROLE = "core_app"

APPEND_ONLY = ("audit_log",)
ROW_RIGHTS = (
    "app_settings",
    "courses",
    "glossary_terms",
    "groups",
    "learning_answers",
    "learning_attempt_questions",
    "learning_course_groups",
    "learning_courses",
    "learning_final_tests",
    "learning_grades",
    "learning_module_progress",
    "learning_modules",
    "learning_questions",
    "learning_slide_views",
    "learning_test_attempts",
    "lesson_progress",
    "lessons",
    "memberships",
    "modules",
    "problem_reports",
    "proposals",
    "questions",
    "quiz_answers",
    "quiz_attempts",
    "topics",
    "users",
)


def upgrade() -> None:
    for table in APPEND_ONLY:
        op.execute(f"GRANT SELECT, INSERT ON {SCHEMA}.{table} TO {APP_ROLE}")
    for table in ROW_RIGHTS:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.{table} TO {APP_ROLE}")


def downgrade() -> None:
    for table in APPEND_ONLY + ROW_RIGHTS:
        op.execute(f"REVOKE ALL ON {SCHEMA}.{table} FROM {APP_ROLE}")
