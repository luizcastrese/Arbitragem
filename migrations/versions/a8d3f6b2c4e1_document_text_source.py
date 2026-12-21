"""origem do texto lido de cada documento (texto, OCR, legenda) e legenda de foto

Revision ID: a8d3f6b2c4e1
Revises: c6e2a9f4d8b3
Create Date: 2026-12-21
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8d3f6b2c4e1"
down_revision: Union[str, None] = "c6e2a9f4d8b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("text_source", sa.String(), nullable=True))
        batch.add_column(sa.Column("caption", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_column("caption")
        batch.drop_column("text_source")
