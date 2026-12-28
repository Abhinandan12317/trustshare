"""Complete missing features: MFA, OAuth2, file metadata, expiration reminders, orgs & teams.

Revision ID: 0005_complete_features
Revises: 0004_merge_heads
Create Date: 2026-12-28 00:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_complete_features"
down_revision: Union[str, None] = "0004_merge_heads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(inspector, table_name: str, col_name: str) -> bool:
    return col_name in {c["name"] for c in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables:
        with op.batch_alter_table("users") as batch_op:
            if not _has_column(inspector, "users", "mfa_enabled"):
                batch_op.add_column(
                    sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if not _has_column(inspector, "users", "mfa_secret"):
                batch_op.add_column(sa.Column("mfa_secret", sa.String(length=128), nullable=True))
            if not _has_column(inspector, "users", "mfa_recovery_hashes"):
                batch_op.add_column(sa.Column("mfa_recovery_hashes", sa.Text(), nullable=True))
            if not _has_column(inspector, "users", "oauth_provider"):
                batch_op.add_column(sa.Column("oauth_provider", sa.String(length=32), nullable=True))
            if not _has_column(inspector, "users", "oauth_subject"):
                batch_op.add_column(sa.Column("oauth_subject", sa.String(length=255), nullable=True))

    if "files" in tables:
        with op.batch_alter_table("files") as batch_op:
            if not _has_column(inspector, "files", "description"):
                batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
            if not _has_column(inspector, "files", "tags"):
                batch_op.add_column(sa.Column("tags", sa.String(length=500), nullable=True))

    if "shares" in tables:
        with op.batch_alter_table("shares") as batch_op:
            if not _has_column(inspector, "shares", "reminder_sent_at"):
                batch_op.add_column(
                    sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True)
                )

    if "organizations" not in tables:
        op.create_table(
            "organizations",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("slug", sa.String(length=100), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("storage_quota_bytes", sa.BigInteger(), nullable=False, server_default="10737418240"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("slug"),
        )
        op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)
        op.create_index("ix_organizations_owner_id", "organizations", ["owner_id"], unique=False)

    if "organization_members" not in tables:
        op.create_table(
            "organization_members",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("organization_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("org_role", sa.String(length=32), nullable=False, server_default="MEMBER"),
            sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "user_id", name="uq_org_member"),
        )
        op.create_index("ix_organization_members_organization_id", "organization_members", ["organization_id"])
        op.create_index("ix_organization_members_user_id", "organization_members", ["user_id"])

    if "teams" not in tables:
        op.create_table(
            "teams",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("organization_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("created_by", sa.Uuid(as_uuid=False), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "name", name="uq_org_team_name"),
        )
        op.create_index("ix_teams_organization_id", "teams", ["organization_id"])

    if "team_members" not in tables:
        op.create_table(
            "team_members",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("team_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("team_role", sa.String(length=32), nullable=False, server_default="MEMBER"),
            sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("team_id", "user_id", name="uq_team_member"),
        )
        op.create_index("ix_team_members_team_id", "team_members", ["team_id"])
        op.create_index("ix_team_members_user_id", "team_members", ["user_id"])

    if "team_file_shares" not in tables:
        op.create_table(
            "team_file_shares",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("team_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("file_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("shared_by", sa.Uuid(as_uuid=False), nullable=True),
            sa.Column("permission_level", sa.String(length=32), nullable=False, server_default="VIEWER"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["shared_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("team_id", "file_id", name="uq_team_file_share"),
        )
        op.create_index("ix_team_file_shares_team_id", "team_file_shares", ["team_id"])
        op.create_index("ix_team_file_shares_file", "team_file_shares", ["file_id"])

    if "folder_shares" not in tables:
        op.create_table(
            "folder_shares",
            sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("folder_id", sa.Uuid(as_uuid=False), nullable=False),
            sa.Column("shared_by", sa.Uuid(as_uuid=False), nullable=True),
            sa.Column("recipient_user_id", sa.Uuid(as_uuid=False), nullable=True),
            sa.Column("team_id", sa.Uuid(as_uuid=False), nullable=True),
            sa.Column("permission_level", sa.String(length=32), nullable=False, server_default="VIEWER"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["folder_id"], ["folders.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["shared_by"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["recipient_user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_folder_shares_folder", "folder_shares", ["folder_id"])
        op.create_index("ix_folder_shares_recipient", "folder_shares", ["recipient_user_id"])
        op.create_index("ix_folder_shares_team", "folder_shares", ["team_id"])


def downgrade() -> None:
    op.drop_table("folder_shares")
    op.drop_table("team_file_shares")
    op.drop_table("team_members")
    op.drop_table("teams")
    op.drop_table("organization_members")
    op.drop_table("organizations")
    with op.batch_alter_table("shares") as batch_op:
        batch_op.drop_column("reminder_sent_at")
    with op.batch_alter_table("files") as batch_op:
        batch_op.drop_column("tags")
        batch_op.drop_column("description")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("oauth_subject")
        batch_op.drop_column("oauth_provider")
        batch_op.drop_column("mfa_recovery_hashes")
        batch_op.drop_column("mfa_secret")
        batch_op.drop_column("mfa_enabled")
