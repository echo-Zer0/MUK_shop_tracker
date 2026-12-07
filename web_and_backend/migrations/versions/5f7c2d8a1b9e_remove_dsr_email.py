"""Remove email from DSR accounts.

Revision ID: 5f7c2d8a1b9e
Revises: d40d59e1e9a0
"""

from alembic import op
import sqlalchemy as sa


revision = "5f7c2d8a1b9e"
down_revision = "d40d59e1e9a0"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite requires foreign-key checks to be disabled while batch mode
    # replaces a referenced table.
    op.execute("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("employees", schema=None) as batch_op:
        batch_op.drop_column("email")
    op.execute("PRAGMA foreign_keys=ON")


def downgrade():
    with op.batch_alter_table("employees", schema=None) as batch_op:
        batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
