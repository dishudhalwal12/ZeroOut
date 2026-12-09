"""security sessions (refresh/revoked tokens, lockout) and prediction uncertainty

Revision ID: c7d9e2f4a1b8
Revises: b6cf3a220292
Create Date: 2026-12-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7d9e2f4a1b8'
down_revision: Union[str, None] = 'b6cf3a220292'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('must_change_password', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('failed_login_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('users', sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True))

    op.add_column('predictions', sa.Column('demand_low', sa.Float(), nullable=True))
    op.add_column('predictions', sa.Column('demand_high', sa.Float(), nullable=True))
    op.add_column('predictions', sa.Column('dos_low', sa.Float(), nullable=True))
    op.add_column('predictions', sa.Column('dos_high', sa.Float(), nullable=True))
    op.add_column('predictions', sa.Column('stockout_date_earliest', sa.Date(), nullable=True))
    op.add_column('predictions', sa.Column('stockout_date_latest', sa.Date(), nullable=True))
    op.add_column('predictions', sa.Column('model_feature_importances', sa.Text(), nullable=False, server_default='{}'))

    op.create_table('refresh_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('jti', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('replaced_by_jti', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('jti'),
    )
    op.create_index(op.f('ix_refresh_tokens_id'), 'refresh_tokens', ['id'], unique=False)
    op.create_index(op.f('ix_refresh_tokens_jti'), 'refresh_tokens', ['jti'], unique=False)
    op.create_index(op.f('ix_refresh_tokens_user_id'), 'refresh_tokens', ['user_id'], unique=False)
    op.create_index('ix_refresh_tokens_user_revoked', 'refresh_tokens', ['user_id', 'revoked_at'], unique=False)

    op.create_table('revoked_tokens',
        sa.Column('jti', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('jti'),
    )
    op.create_index(op.f('ix_revoked_tokens_jti'), 'revoked_tokens', ['jti'], unique=False)
    op.create_index(op.f('ix_revoked_tokens_user_id'), 'revoked_tokens', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('revoked_tokens')
    op.drop_table('refresh_tokens')
    op.drop_column('predictions', 'model_feature_importances')
    op.drop_column('predictions', 'stockout_date_latest')
    op.drop_column('predictions', 'stockout_date_earliest')
    op.drop_column('predictions', 'dos_high')
    op.drop_column('predictions', 'dos_low')
    op.drop_column('predictions', 'demand_high')
    op.drop_column('predictions', 'demand_low')
    op.drop_column('users', 'locked_until')
    op.drop_column('users', 'failed_login_count')
    op.drop_column('users', 'must_change_password')
