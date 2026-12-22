"""embedding progress"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("repositories", "queued_at", new_column_name="last_active_at")
    op.add_column("chunks", sa.Column("embedding_key", sa.Text(), nullable=True))
    op.create_index("ix_chunks_embedding_key", "chunks", ["embedding_key"])


def downgrade() -> None:
    op.drop_index("ix_chunks_embedding_key", table_name="chunks")
    op.drop_column("chunks", "embedding_key")
    op.alter_column("repositories", "last_active_at", new_column_name="queued_at")
