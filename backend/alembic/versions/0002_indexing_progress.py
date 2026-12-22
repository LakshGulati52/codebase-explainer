"""indexing progress"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("skipped_files", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.add_column(
        "repositories",
        sa.Column(
            "queued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("repositories", "queued_at")
    op.drop_column("repositories", "skipped_files")
