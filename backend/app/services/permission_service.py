from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_RANK, FileStatus, PermissionLevel, RoleName
from app.core.exceptions import AuthorizationError
from app.models.file import File
from app.models.organization import FolderShare, TeamFileShare, TeamMember
from app.models.share import Share
from app.models.user import User
from app.repositories.permission_repository import PermissionRepository
from app.repositories.share_repository import ShareRepository


class PermissionService:
    """Centralized resource-level authorization service (never trusts client-supplied roles or owner IDs)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.perm_repo = PermissionRepository(db)
        self.share_repo = ShareRepository(db)

    @staticmethod
    def check_file_ownership(file: File, user: User) -> bool:
        return file.owner_id == user.id

    def _merge_best(
        self, current: PermissionLevel | None, candidate: PermissionLevel
    ) -> PermissionLevel:
        if current is None or PERMISSION_RANK[candidate] > PERMISSION_RANK[current]:
            return candidate
        return current

    def _get_user_team_ids(self, user_id: str) -> list[str]:
        return list(
            self.db.scalars(select(TeamMember.team_id).where(TeamMember.user_id == user_id)).all()
        )

    def get_effective_permission(self, file: File, user: User) -> PermissionLevel | None:
        if file.status != FileStatus.AVAILABLE.value:
            return None
        if self.check_file_ownership(file, user):
            return PermissionLevel.OWNER

        now = datetime.now(timezone.utc)
        best_level: PermissionLevel | None = None

        active_share = self.share_repo.get_active_user_share(file.id, user.id)
        if active_share and self.is_share_usable(active_share, check_downloads=False):
            best_level = self._merge_best(best_level, PermissionLevel(active_share.permission_level))

        # Check explicit FilePermission record; if user only ever received access via a share
        # that has since expired or been revoked, do not leave stale access behind.
        explicit = self.perm_repo.get_permission(file.id, user.id)
        if explicit:
            has_any_share = self.db.scalar(
                select(Share.id).where(Share.file_id == file.id, Share.recipient_id == user.id)
            )
            if not has_any_share:
                best_level = self._merge_best(best_level, PermissionLevel(explicit.permission_level))

        # Inherit access from team file shares
        team_ids = self._get_user_team_ids(user.id)
        if team_ids:
            team_shares = self.db.scalars(
                select(TeamFileShare).where(
                    TeamFileShare.file_id == file.id,
                    TeamFileShare.team_id.in_(team_ids),
                )
            ).all()
            for ts in team_shares:
                exp = self._normalize_dt(ts.expires_at)
                if exp is None or exp > now:
                    best_level = self._merge_best(best_level, PermissionLevel(ts.permission_level))

        # Inherit access from shared parent folders (direct user or team)
        if file.folder_id:
            clauses = [FolderShare.recipient_user_id == user.id]
            if team_ids:
                clauses.append(FolderShare.team_id.in_(team_ids))
            folder_shares = self.db.scalars(
                select(FolderShare).where(
                    FolderShare.folder_id == file.folder_id,
                    or_(*clauses),
                )
            ).all()
            for fs in folder_shares:
                exp = self._normalize_dt(fs.expires_at)
                if exp is None or exp > now:
                    best_level = self._merge_best(best_level, PermissionLevel(fs.permission_level))

        # Guests are strictly view-only: they can only receive and preview shared files.
        if best_level is not None and user.role and user.role.name == RoleName.GUEST.value:
            return PermissionLevel.VIEWER

        return best_level

    def check_user_permission(
        self, file: File, user: User, required_level: PermissionLevel
    ) -> bool:
        effective = self.get_effective_permission(file, user)
        if effective is None:
            return False
        return PERMISSION_RANK[effective] >= PERMISSION_RANK[required_level]

    def can_view_file(self, file: File, user: User) -> bool:
        return self.check_user_permission(file, user, PermissionLevel.VIEWER)

    def can_download_file(self, file: File, user: User) -> bool:
        if user.role and user.role.name == RoleName.GUEST.value:
            return False
        return self.check_user_permission(file, user, PermissionLevel.DOWNLOADER)

    def can_share_file(self, file: File, user: User) -> bool:
        if user.role and user.role.name in {RoleName.SUPER_ADMIN.value, RoleName.GUEST.value}:
            return False
        return self.check_file_ownership(file, user)

    def can_delete_file(self, file: File, user: User) -> bool:
        return self.check_file_ownership(file, user)

    def can_update_permission(self, file: File, user: User) -> bool:
        return self.check_file_ownership(file, user)

    @staticmethod
    def _normalize_dt(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    def is_share_usable(self, share: Share, check_downloads: bool = True) -> bool:
        if share.is_revoked:
            return False
        if share.file is None or share.file.status != FileStatus.AVAILABLE.value:
            return False
        now = datetime.now(timezone.utc)
        expires_at = self._normalize_dt(share.expires_at)
        if expires_at is not None and expires_at <= now:
            return False
        if check_downloads and share.max_downloads is not None:
            if share.download_count >= share.max_downloads:
                return False
        return True

    def validate_share_access(self, share: Share, require_download: bool = False) -> None:
        if share.is_revoked:
            raise AuthorizationError("This share has been revoked.")
        if share.file is None or share.file.status != FileStatus.AVAILABLE.value:
            raise AuthorizationError("The shared file is no longer available.")
        expires_at = self._normalize_dt(share.expires_at)
        if expires_at is not None and expires_at <= datetime.now(timezone.utc):
            raise AuthorizationError("This share link has expired.")
        if require_download:
            if PERMISSION_RANK[PermissionLevel(share.permission_level)] < PERMISSION_RANK[PermissionLevel.DOWNLOADER]:
                raise AuthorizationError("This share grants view-only access; downloading is not permitted.")
            if share.max_downloads is not None and share.download_count >= share.max_downloads:
                raise AuthorizationError("Maximum download limit reached for this share.")
