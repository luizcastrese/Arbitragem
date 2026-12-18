"""manifestações por lançamento da memória locatícia e checklist documental

Revision ID: c6e2a9f4d8b3
Revises: f5c2a8d4b1e7
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c6e2a9f4d8b3"
down_revision: Union[str, None] = "f5c2a8d4b1e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rental_statements",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String(), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("party", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("target", sa.String(), nullable=False),
        sa.Column("item", sa.String(), nullable=False),
        sa.Column("scenario_index", sa.Integer(), nullable=True),
        sa.Column("scenario_sha256", sa.String(), nullable=True),
        sa.Column("memory_sha256", sa.String(), nullable=True),
        sa.Column("stance", sa.String(), nullable=False),
        sa.Column("scope", sa.String(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("document_id", sa.String(), nullable=True),
        sa.Column("reply_to", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "sequence"),
    )
    op.create_index("ix_rental_statements_case_id", "rental_statements", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_rental_statements_case_id", table_name="rental_statements")
    op.drop_table("rental_statements")
