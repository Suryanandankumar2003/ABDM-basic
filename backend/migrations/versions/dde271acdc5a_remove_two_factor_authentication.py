"""remove two factor authentication"""
from alembic import op
import sqlalchemy as sa


revision = 'dde271acdc5a'
down_revision = '564da6e13d6d'
branch_labels = None
depends_on = None

def upgrade():
    op.drop_column('users', 'mfa_enabled')
    op.drop_column('users', 'mfa_secret')
    op.drop_column('users', 'mfa_last_step')

def downgrade():
    op.add_column('users', sa.Column('mfa_last_step', sa.INTEGER(), nullable=True))
    op.add_column('users', sa.Column('mfa_secret', sa.TEXT(), nullable=True))
    op.add_column('users', sa.Column('mfa_enabled', sa.BOOLEAN(), nullable=False, server_default=sa.false()))
