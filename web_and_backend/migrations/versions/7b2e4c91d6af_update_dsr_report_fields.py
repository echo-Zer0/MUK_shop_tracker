"""Align daily DSR report fields with the mobile report.

Revision ID: 7b2e4c91d6af
Revises: 5f7c2d8a1b9e
"""

from alembic import op
import sqlalchemy as sa


revision = "7b2e4c91d6af"
down_revision = "5f7c2d8a1b9e"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("dsr_reports", schema=None) as batch_op:
        batch_op.drop_column("collection")
        batch_op.alter_column(
            "total_agent_qt", new_column_name="retail_merchant_till_date"
        )
        batch_op.alter_column("total_txn_target", new_column_name="today_txn_target")
        batch_op.alter_column("achievement", new_column_name="today_txn_achieved")
        batch_op.drop_column("today_txn")


def downgrade():
    with op.batch_alter_table("dsr_reports", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("collection", sa.Float(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("today_txn", sa.Float(), nullable=True)
        )
        batch_op.alter_column(
            "retail_merchant_till_date", new_column_name="total_agent_qt"
        )
        batch_op.alter_column("today_txn_target", new_column_name="total_txn_target")
        batch_op.alter_column("today_txn_achieved", new_column_name="achievement")
