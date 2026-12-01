"""Join the two heads that `lti_roster_sync` (#261) and `module_page_range` left.

Both revisions follow `course_owner`: their pull requests were tested against a `main` that
lacked the other. `alembic upgrade head` refuses two heads, so core would not start. This
revision follows both and changes nothing in the database; a database at either head, or at
`course_owner`, upgrades through it.

Revision ID: merge_roster_and_page_range
Revises: lti_roster_sync, module_page_range
Create Date: 2026-12-02 06:30
"""

revision = "merge_roster_and_page_range"
down_revision = ("lti_roster_sync", "module_page_range")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
