"""procurement PO link, medicine shelf life, nullable days_of_stock

Revision ID: d8a3f1c6b902
Revises: c7d9e2f4a1b8
Create Date: 2026-12-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd8a3f1c6b902'
down_revision: Union[str, None] = 'c7d9e2f4a1b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('medicines', sa.Column('default_shelf_life_days', sa.Integer(), nullable=False, server_default='365'))
    # Batch mode: copy-and-move on SQLite (ALTER ADD CONSTRAINT unsupported),
    # plain ALTERs on PostgreSQL.
    with op.batch_alter_table('purchase_orders') as batch_op:
        batch_op.add_column(sa.Column('recommendation_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('estimated_cost', sa.Float(), nullable=True))
        batch_op.create_foreign_key(
            'fk_purchase_orders_recommendation_id_recommendations',
            'recommendations', ['recommendation_id'], ['id'], ondelete='SET NULL',
        )
        batch_op.create_index(batch_op.f('ix_purchase_orders_recommendation_id'), ['recommendation_id'], unique=False)

    # Zero-demand DOS is now NULL (unbounded) instead of the 999.0 sentinel.
    with op.batch_alter_table('predictions') as batch_op:
        batch_op.alter_column('days_of_stock', existing_type=sa.Float(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table('predictions') as batch_op:
        batch_op.alter_column('days_of_stock', existing_type=sa.Float(), nullable=False)
    with op.batch_alter_table('purchase_orders') as batch_op:
        batch_op.drop_index(batch_op.f('ix_purchase_orders_recommendation_id'))
        batch_op.drop_constraint('fk_purchase_orders_recommendation_id_recommendations', type_='foreignkey')
        batch_op.drop_column('estimated_cost')
        batch_op.drop_column('recommendation_id')
    op.drop_column('medicines', 'default_shelf_life_days')
