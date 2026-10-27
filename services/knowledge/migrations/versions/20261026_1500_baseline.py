"""Baseline: the knowledge schema and the knowledge_rw role come from the database init script.

Later migrations add tables. This one only records where knowledge's history starts.

Revision ID: 0001
Revises:
Create Date: 2026-10-26 15:00
"""

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
