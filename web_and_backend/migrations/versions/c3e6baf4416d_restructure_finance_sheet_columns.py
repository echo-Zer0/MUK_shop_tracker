"""restructure finance sheet columns

Revision ID: c3e6baf4416d
Revises: 3ec5a19f9b1d
Create Date: 2026-12-18 21:54:13.918251

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3e6baf4416d'
down_revision = '3ec5a19f9b1d'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('finance_sheet_entries', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'column_key',
                sa.String(length=32),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                'given_6_bl',
                sa.Float(),
                nullable=False,
                server_default=sa.text('0'),
            )
        )
        batch_op.add_column(
            sa.Column(
                'receive_by_payment',
                sa.Float(),
                nullable=False,
                server_default=sa.text('0'),
            )
        )
        batch_op.add_column(
            sa.Column(
                'receive_by_balance',
                sa.Float(),
                nullable=False,
                server_default=sa.text('0'),
            )
        )
        batch_op.alter_column(
            'employee_id', existing_type=sa.Integer(), nullable=True
        )
        batch_op.alter_column(
            'receive_2_cash', new_column_name='given_2_cash'
        )
        batch_op.alter_column(
            'receive_3_bl', new_column_name='given_3_bl'
        )
        batch_op.alter_column(
            'receive_4_bl', new_column_name='given_4_bl'
        )
        batch_op.alter_column(
            'receive_5_bl', new_column_name='given_5_bl'
        )
        batch_op.alter_column(
            'given_by_bank', new_column_name='receive_by_bank'
        )
        batch_op.alter_column(
            'given_by_crm', new_column_name='receive_by_crm'
        )
        batch_op.alter_column(
            'given_by_cash', new_column_name='receive_by_cash'
        )
        batch_op.create_unique_constraint(
            'uq_finance_entry_sheet_column', ['sheet_id', 'column_key']
        )


def downgrade():
    op.execute('DELETE FROM finance_sheet_entries WHERE employee_id IS NULL')
    with op.batch_alter_table('finance_sheet_entries', schema=None) as batch_op:
        batch_op.drop_constraint(
            'uq_finance_entry_sheet_column', type_='unique'
        )
        batch_op.alter_column(
            'receive_by_cash', new_column_name='given_by_cash'
        )
        batch_op.alter_column(
            'receive_by_crm', new_column_name='given_by_crm'
        )
        batch_op.alter_column(
            'receive_by_bank', new_column_name='given_by_bank'
        )
        batch_op.alter_column(
            'given_5_bl', new_column_name='receive_5_bl'
        )
        batch_op.alter_column(
            'given_4_bl', new_column_name='receive_4_bl'
        )
        batch_op.alter_column(
            'given_3_bl', new_column_name='receive_3_bl'
        )
        batch_op.alter_column(
            'given_2_cash', new_column_name='receive_2_cash'
        )
        batch_op.alter_column(
            'employee_id', existing_type=sa.Integer(), nullable=False
        )
        batch_op.drop_column('receive_by_balance')
        batch_op.drop_column('receive_by_payment')
        batch_op.drop_column('given_6_bl')
        batch_op.drop_column('column_key')
