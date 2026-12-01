"""monitoring runs and trend registry

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-02 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('monitoring_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('org_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('week', sa.Date(), nullable=False),
    sa.Column('trigger', sa.String(length=16), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('signals', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_monitoring_runs_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_monitoring_runs_project_id_projects'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_monitoring_runs'))
    )
    op.create_index(op.f('ix_monitoring_runs_org_id'), 'monitoring_runs', ['org_id'], unique=False)
    op.create_index(op.f('ix_monitoring_runs_project_id'), 'monitoring_runs', ['project_id'], unique=False)
    op.create_index(op.f('ix_monitoring_runs_created_at'), 'monitoring_runs', ['created_at'], unique=False)
    op.create_table('monitoring_trends',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('org_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('metric', sa.String(length=64), nullable=False),
    sa.Column('direction', sa.String(length=8), nullable=False),
    sa.Column('since', sa.Date(), nullable=True),
    sa.Column('last_week', sa.Date(), nullable=True),
    sa.Column('weeks_outside', sa.SmallInteger(), nullable=False),
    sa.Column('cumulative', sa.Float(), nullable=False),
    sa.Column('deviation', sa.Float(), nullable=True),
    sa.Column('bad', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('resolution', sa.String(length=16), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('decided_by', sa.String(length=320), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_monitoring_trends_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_monitoring_trends_project_id_projects'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_monitoring_trends'))
    )
    op.create_index(op.f('ix_monitoring_trends_org_id'), 'monitoring_trends', ['org_id'], unique=False)
    op.create_index(op.f('ix_monitoring_trends_project_id'), 'monitoring_trends', ['project_id'], unique=False)
    op.create_index(op.f('ix_monitoring_trends_metric'), 'monitoring_trends', ['metric'], unique=False)
    op.create_index(op.f('ix_monitoring_trends_status'), 'monitoring_trends', ['status'], unique=False)


def downgrade() -> None:
    op.drop_table('monitoring_trends')
    op.drop_table('monitoring_runs')
