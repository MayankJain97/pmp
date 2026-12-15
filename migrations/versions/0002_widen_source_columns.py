"""widen sources.reliability and sources.import_status (Postgres enforces lengths, SQLite does not)

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('sources') as b:
        b.alter_column('reliability', existing_type=sa.String(30), type_=sa.String(200), existing_nullable=False)
        b.alter_column('import_status', existing_type=sa.String(40), type_=sa.String(200), existing_nullable=False)


def downgrade() -> None:
    pass  # shortening the columns again could cut stored text
