"""Remove any existing organization/team memberships held by Super Admin users.

Revision ID: 0007_cleanup_sa_org
Revises: 0006_role_requests
Create Date: 2026-12-31 00:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_cleanup_sa_org"
down_revision: Union[str, None] = "0006_role_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if not {"users", "roles", "organizations", "organization_members", "team_members"}.issubset(tables):
        return

    super_admin_ids = [
        row[0]
        for row in bind.execute(
            sa.text(
                """
                SELECT u.id
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE r.name = 'Super Admin'
                """
            )
        ).fetchall()
    ]
    if not super_admin_ids:
        return

    for sa_id in super_admin_ids:
        bind.execute(
            sa.text("DELETE FROM team_members WHERE user_id = :uid"),
            {"uid": sa_id},
        )
        bind.execute(
            sa.text("DELETE FROM organization_members WHERE user_id = :uid"),
            {"uid": sa_id},
        )

        # Reassign ownership of any org owned by a Super Admin if another member exists
        owned_orgs = bind.execute(
            sa.text("SELECT id FROM organizations WHERE owner_id = :uid"),
            {"uid": sa_id},
        ).fetchall()
        for (org_id,) in owned_orgs:
            replacement = bind.execute(
                sa.text(
                    """
                    SELECT user_id FROM organization_members
                    WHERE organization_id = :oid
                    ORDER BY joined_at ASC
                    LIMIT 1
                    """
                ),
                {"oid": org_id},
            ).fetchone()
            if replacement:
                bind.execute(
                    sa.text("UPDATE organizations SET owner_id = :new_owner WHERE id = :oid"),
                    {"new_owner": replacement[0], "oid": org_id},
                )
                bind.execute(
                    sa.text(
                        "UPDATE organization_members SET org_role = 'OWNER' WHERE organization_id = :oid AND user_id = :new_owner"
                    ),
                    {"oid": org_id, "new_owner": replacement[0]},
                )


def downgrade() -> None:
    pass
