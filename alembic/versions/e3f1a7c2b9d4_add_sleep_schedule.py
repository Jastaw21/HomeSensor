"""add sleep schedule

Revision ID: e3f1a7c2b9d4
Revises: d6d36ca1f45c
Create Date: 2026-12-04 12:00:00.000000

"""
from datetime import time
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3f1a7c2b9d4'
down_revision: Union[str, Sequence[str], None] = 'd6d36ca1f45c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

WEEKNIGHT = (time(21, 0), time(7, 0))
WEEKEND = (time(22, 0), time(8, 0))  # Friday and Saturday nights


def upgrade() -> None:
    """Upgrade schema."""
    table = op.create_table('sleep_schedule',
    sa.Column('weekday', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('sleep', sa.Time(), nullable=True),
    sa.Column('wake', sa.Time(), nullable=True),
    sa.PrimaryKeyConstraint('weekday')
    )
    op.bulk_insert(table, [
        {"weekday": day, "sleep": sleep, "wake": wake}
        for day in range(7)
        for sleep, wake in [WEEKEND if day in (4, 5) else WEEKNIGHT]
    ])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('sleep_schedule')
