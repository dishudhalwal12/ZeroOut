"""supplier multi-criteria fields + consumption stockout-censoring flag

Revision ID: b8d3c5a6e902
Revises: a7c9e2f4b108
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b8d3c5a6e902'
down_revision: Union[str, None] = 'a7c9e2f4b108'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('suppliers', sa.Column('price_factor', sa.Float(), nullable=False, server_default='1.0'))
    op.add_column('suppliers', sa.Column('reliability_score', sa.Integer(), nullable=False, server_default='80'))
    op.add_column('suppliers', sa.Column('min_order_quantity', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('consumption_history', sa.Column('stockout_censored', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('consumption_history', 'stockout_censored')
    op.drop_column('suppliers', 'min_order_quantity')
    op.drop_column('suppliers', 'reliability_score')
    op.drop_column('suppliers', 'price_factor')
