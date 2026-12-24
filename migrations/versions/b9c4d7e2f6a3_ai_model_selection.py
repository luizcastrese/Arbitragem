"""política, catálogo e benchmarks da seleção de modelos; custo por chamada

Revision ID: b9c4d7e2f6a3
Revises: a8d3f6b2c4e1
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b9c4d7e2f6a3"
down_revision: Union[str, None] = "a8d3f6b2c4e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("llm_executions") as batch:
        batch.add_column(sa.Column("cost_microusd", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("expected_cost_microusd", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("escalated", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "ai_policy_versions",
        sa.Column("version", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ai_catalog_snapshots",
        sa.Column("sha256", sa.String(), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("models_count", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_catalog_snapshots_fetched_at", "ai_catalog_snapshots", ["fetched_at"])
    op.create_table(
        "ai_benchmark_results",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("dataset", sa.String(), nullable=False),
        sa.Column("dataset_sha256", sa.String(), nullable=False),
        sa.Column("split", sa.String(), nullable=False),
        sa.Column("prompt_sha256", sa.String(), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("minor", sa.Integer(), nullable=False),
        sa.Column("critical", sa.Integer(), nullable=False),
        sa.Column("metrics_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for column in ("stage", "model", "created_at"):
        op.create_index(f"ix_ai_benchmark_results_{column}", "ai_benchmark_results", [column])


def downgrade() -> None:
    op.drop_table("ai_benchmark_results")
    op.drop_table("ai_catalog_snapshots")
    op.drop_table("ai_policy_versions")
    with op.batch_alter_table("llm_executions") as batch:
        batch.drop_column("escalated")
        batch.drop_column("expected_cost_microusd")
        batch.drop_column("cost_microusd")
