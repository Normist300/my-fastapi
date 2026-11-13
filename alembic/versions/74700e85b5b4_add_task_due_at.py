"""Add optional task due date."""

import sqlalchemy as sa

from alembic import op

revision = "74700e85b5b4"
down_revision = "dae6018affa6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "task",
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("task", "due_at")
