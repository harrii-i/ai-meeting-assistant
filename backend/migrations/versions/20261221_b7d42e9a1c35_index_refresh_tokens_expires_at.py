"""index refresh_tokens.expires_at

Supports the periodic purge of expired refresh tokens, which deletes by
``expires_at < now()`` in batches.

Revision ID: b7d42e9a1c35
Revises: 12e4b1f8f72c
Create Date: 2026-12-21 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b7d42e9a1c35'
down_revision: Union[str, Sequence[str], None] = '12e4b1f8f72c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(op.f('ix_refresh_tokens_expires_at'), 'refresh_tokens', ['expires_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_refresh_tokens_expires_at'), table_name='refresh_tokens')
