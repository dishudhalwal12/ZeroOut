"""prediction_jobs table (DB-persisted prediction run jobs)

Revision ID: a7c9e2f4b108
Revises: d8a3f1c6b902
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7c9e2f4b108'
down_revision: Union[str, None] = 'd8a3f1c6b902'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'prediction_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('facility_id', sa.Integer(), nullable=True),
        sa.Column('medicine_id', sa.Integer(), nullable=True),
        sa.Column('requested_by_user_id', sa.Integer(), nullable=True),
        sa.Column('predictions_count', sa.Integer(), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['facility_id'], ['facilities.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['medicine_id'], ['medicines.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_prediction_jobs_id'), 'prediction_jobs', ['id'], unique=False)
    op.create_index(op.f('ix_prediction_jobs_status'), 'prediction_jobs', ['status'], unique=False)
    op.create_index(op.f('ix_prediction_jobs_facility_id'), 'prediction_jobs', ['facility_id'], unique=False)
    op.create_index(op.f('ix_prediction_jobs_medicine_id'), 'prediction_jobs', ['medicine_id'], unique=False)
    op.create_index(op.f('ix_prediction_jobs_requested_by_user_id'), 'prediction_jobs', ['requested_by_user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('prediction_jobs')
