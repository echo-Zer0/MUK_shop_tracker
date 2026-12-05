"""Add DSR shop assignment and agent CSV fields

Revision ID: 79f04cc6be00
Revises: 843d1952ed2a
Create Date: 2026-12-05 15:37:44.410348

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '79f04cc6be00'
down_revision = '843d1952ed2a'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE shops ADD COLUMN dsr_id INTEGER REFERENCES employees(id)")
    op.add_column('shops', sa.Column('sl', sa.Integer(), nullable=True))
    op.add_column('shops', sa.Column('agent_number', sa.String(length=64), nullable=True))
    op.add_column('shops', sa.Column('agent_balance', sa.Float(), nullable=True))
    op.add_column('shops', sa.Column('last_day_ci_amt', sa.Float(), nullable=True))
    op.add_column('shops', sa.Column('last_day_co_amt', sa.Float(), nullable=True))
    op.create_index(op.f('ix_shops_agent_number'), 'shops', ['agent_number'], unique=False)
    op.create_index(op.f('ix_shops_dsr_id'), 'shops', ['dsr_id'], unique=False)


def downgrade():
    with op.batch_alter_table('shops', schema=None) as batch_op:
        batch_op.drop_constraint('fk_shops_dsr_id_employees', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_shops_dsr_id'))
        batch_op.drop_index(batch_op.f('ix_shops_agent_number'))
        batch_op.drop_column('last_day_co_amt')
        batch_op.drop_column('last_day_ci_amt')
        batch_op.drop_column('agent_balance')
        batch_op.drop_column('agent_number')
        batch_op.drop_column('sl')
        batch_op.drop_column('dsr_id')
