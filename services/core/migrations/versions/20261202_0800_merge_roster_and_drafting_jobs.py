"""Join the two heads that `drafting_jobs` (#242) and `merge_roster_and_page_range` left.

The drafting-jobs pull request was tested against a `main` without the roster revision. This
revision follows both and changes nothing in the database.

Revision ID: merge_roster_and_drafting_jobs
Revises: merge_roster_and_page_range, drafting_jobs
Create Date: 2026-12-02 08:00
"""

revision = "merge_roster_and_drafting_jobs"
down_revision = ("merge_roster_and_page_range", "drafting_jobs")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
