"""The medical reviewer (#244, ADR-0011, PRN-07).

`users_roles_known` gains `medical_reviewer`, a role that only an administrator grants. A
question proposal records the reviewer's approval in three columns: who, when, and which version
of the question. The table grant of `core_app_grants` covers the new columns.

The downgrade restores the old check as NOT VALID: it binds new and changed rows, and a user who
holds the role keeps the row as it is. The code before this revision ignores a role it does not
know, and an upgrade validates the full check again.

Revision ID: medical_review
Revises: 43937f642d1e (merge of summaries and xapi)
Create Date: 2026-12-02 10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "medical_review"
down_revision = "43937f642d1e"
branch_labels = None
depends_on = None

SCHEMA = "core"
ROLES = ["learner", "instructor", "content_owner", "admin"]


def _roles_check(roles: list[str], valid: bool) -> None:
    listed = ",".join(f"'{role}'" for role in roles)
    op.drop_constraint("users_roles_known", "users", schema=SCHEMA)
    op.execute(
        f"ALTER TABLE {SCHEMA}.users ADD CONSTRAINT users_roles_known "
        f"CHECK (roles <@ ARRAY[{listed}]::text[] AND cardinality(roles) > 0)"
        + ("" if valid else " NOT VALID")
    )


def upgrade() -> None:
    _roles_check([*ROLES, "medical_reviewer"], valid=True)
    op.add_column("proposals", sa.Column("medical_approved_by", sa.Text), schema=SCHEMA)
    op.add_column(
        "proposals", sa.Column("medical_approved_at", sa.DateTime(timezone=True)), schema=SCHEMA
    )
    op.add_column("proposals", sa.Column("medical_question_version", sa.Integer), schema=SCHEMA)


def downgrade() -> None:
    op.drop_column("proposals", "medical_question_version", schema=SCHEMA)
    op.drop_column("proposals", "medical_approved_at", schema=SCHEMA)
    op.drop_column("proposals", "medical_approved_by", schema=SCHEMA)
    _roles_check(ROLES, valid=False)
