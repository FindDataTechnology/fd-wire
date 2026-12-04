"""pipeline_runs.actor_sub：执行期携带成员身份（wire-dataset-acl pipeline 路径）。

manual run 入队时落调用者 sub，worker 领取执行时据此做数据集 ACL；空列
存量 run 无成员身份（受限数据集 fail closed，team 不受影响）。

Revision ID: 0057_pipeline_run_actor
Revises: 0056_subject_tracking
Create Date: 2026-12-04
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0057_pipeline_run_actor"
down_revision: Union[str, None] = "0056_subject_tracking"
branch_labels: Union[str, Sequence[str] | None] = None
depends_on: Union[str, Sequence[str] | None] = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "actor_sub" not in _columns("pipeline_runs"):
        op.add_column(
            "pipeline_runs", sa.Column("actor_sub", sa.String(length=64), nullable=True)
        )


def downgrade() -> None:
    if "actor_sub" in _columns("pipeline_runs"):
        op.drop_column("pipeline_runs", "actor_sub")
