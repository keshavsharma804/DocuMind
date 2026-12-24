"""Establish the migration baseline without premature domain tables or extensions.

Revision ID: 0001_foundation
Revises: None
"""

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Alembic creates and records alembic_version as part of this baseline.
    # Domain tables belong to Phase 2; CREATE EXTENSION vector belongs to Phase 5.
    pass


def downgrade() -> None:
    pass
