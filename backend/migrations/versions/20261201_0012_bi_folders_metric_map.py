"""bi folders and agent metric map

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-01 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOLDERS = {
    'overview': 'periodic', 'portfolio': 'periodic', 'retention': 'cohort', 'acquisition': 'cohort',
    'monetisation': 'monetisation',
}


def upgrade() -> None:
    op.add_column('dashboards', sa.Column('folder', sa.String(length=32), server_default='', nullable=False))
    op.create_index(op.f('ix_dashboards_folder'), 'dashboards', ['folder'], unique=False)
    for key, folder in FOLDERS.items():
        op.execute(sa.text("UPDATE dashboards SET folder = :f WHERE template_key = :k").bindparams(f=folder, k=key))
    op.create_table('agent_metric_maps',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('org_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('nodes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('edges', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('version', sa.SmallInteger(), nullable=False),
    sa.Column('updated_by', sa.String(length=320), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_agent_metric_maps_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_agent_metric_maps_project_id_projects'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_metric_maps')),
    sa.UniqueConstraint('project_id', name=op.f('uq_agent_metric_maps_project_id'))
    )
    op.create_index(op.f('ix_agent_metric_maps_org_id'), 'agent_metric_maps', ['org_id'], unique=False)


def downgrade() -> None:
    op.drop_table('agent_metric_maps')
    op.drop_index(op.f('ix_dashboards_folder'), table_name='dashboards')
    op.drop_column('dashboards', 'folder')
