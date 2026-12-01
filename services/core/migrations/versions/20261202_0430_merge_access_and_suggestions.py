"""Join the two heads that `access_stamp` (#251) and `question_suggestions` left.

Both revisions follow `tutor_conversations`: their pull requests were tested against a `main`
that lacked the other. `alembic upgrade head` refuses two heads, so core would not start. This
revision follows both and changes nothing in the database; a database at either head, or at
`tutor_conversations`, upgrades through it.

Revision ID: merge_access_and_suggestions
Revises: access_stamp, question_suggestions
Create Date: 2026-12-02 04:30
"""

revision = "merge_access_and_suggestions"
down_revision = ("access_stamp", "question_suggestions")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
