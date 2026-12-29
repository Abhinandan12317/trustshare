from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.constants import RoleName
from app.core.exceptions import AuthorizationError, ConflictError, ResourceNotFoundError, ValidationError
from app.models.folder import Folder
from app.models.organization import FolderShare, Team, TeamMember
from app.models.user import User
from app.repositories.folder_repository import FolderRepository
from app.repositories.user_repository import UserRepository
from app.schemas.folder import (
    FolderCreateRequest,
    FolderResponse,
    FolderShareCreateRequest,
    FolderShareResponse,
    FolderUpdateRequest,
)
from app.services.notification_service import NotificationService
from app.utils.file_validation import sanitize_folder_name


class FolderService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.folder_repo = FolderRepository(db)
        self.user_repo = UserRepository(db)
        self.notifications = NotificationService(db)

    def _to_response(self, folder: Folder, is_shared: bool = False) -> FolderResponse:
        return FolderResponse(
            id=folder.id,
            name=folder.name,
            owner_id=folder.owner_id,
            parent_folder_id=folder.parent_folder_id,
            created_at=folder.created_at,
            file_count=self.folder_repo.count_files_in_folder(folder.id),
            is_shared=is_shared,
        )

    def create_folder(self, current_user: User, payload: FolderCreateRequest) -> FolderResponse:
        if current_user.role and current_user.role.name == RoleName.GUEST.value:
            raise AuthorizationError("Guest accounts cannot create folders.")
        clean_name = sanitize_folder_name(payload.name)

        if payload.parent_folder_id:
            parent = self.folder_repo.get_by_id(payload.parent_folder_id)
            if not parent:
                raise ResourceNotFoundError("Parent folder not found.")
            if parent.owner_id != current_user.id:
                raise AuthorizationError("You do not have permission to create subfolders here.")

        existing = self.folder_repo.get_by_name_and_parent(
            owner_id=current_user.id,
            parent_folder_id=payload.parent_folder_id,
            name=clean_name,
        )
        if existing:
            raise ConflictError(f"A folder named '{clean_name}' already exists in this location.")

        folder = Folder(
            name=clean_name,
            owner_id=current_user.id,
            parent_folder_id=payload.parent_folder_id,
        )
        self.folder_repo.create(folder)
        self.db.commit()
        return self._to_response(folder)

    def update_folder(
        self, current_user: User, folder_id: str, payload: FolderUpdateRequest
    ) -> FolderResponse:
        folder = self.folder_repo.get_by_id(folder_id)
        if not folder:
            raise ResourceNotFoundError("Folder not found.")
        if folder.owner_id != current_user.id:
            raise AuthorizationError("Only the folder owner can modify this folder.")

        target_name = sanitize_folder_name(payload.name) if payload.name else folder.name
        target_parent_id = folder.parent_folder_id
        if payload.move_to_root:
            target_parent_id = None
        elif payload.parent_folder_id is not None:
            if payload.parent_folder_id == folder.id:
                raise ValidationError("A folder cannot be moved into itself.")
            parent = self.folder_repo.get_by_id(payload.parent_folder_id)
            if not parent or parent.owner_id != current_user.id:
                raise ResourceNotFoundError("Destination parent folder not found.")
            # Prevent cycles
            cursor = parent
            while cursor is not None:
                if cursor.id == folder.id:
                    raise ValidationError("Cannot move a folder into one of its descendants.")
                cursor = self.folder_repo.get_by_id(cursor.parent_folder_id) if cursor.parent_folder_id else None
            target_parent_id = parent.id

        if target_name != folder.name or target_parent_id != folder.parent_folder_id:
            dup = self.folder_repo.get_by_name_and_parent(
                owner_id=current_user.id,
                parent_folder_id=target_parent_id,
                name=target_name,
            )
            if dup and dup.id != folder.id:
                raise ConflictError(f"A folder named '{target_name}' already exists in this location.")

        folder.name = target_name
        folder.parent_folder_id = target_parent_id
        self.db.commit()
        self.db.refresh(folder)
        return self._to_response(folder)

    def list_folders(
        self,
        current_user: User,
        parent_folder_id: str | None = None,
        all_folders: bool = False,
    ) -> list[FolderResponse]:
        owned = self.folder_repo.list_by_owner(
            owner_id=current_user.id,
            parent_folder_id=parent_folder_id,
            all_folders=all_folders,
        )
        results = [self._to_response(f, is_shared=False) for f in owned]

        # Also include folders shared with the user directly or through team membership
        if all_folders or not parent_folder_id:
            team_ids = list(
                self.db.scalars(select(TeamMember.team_id).where(TeamMember.user_id == current_user.id)).all()
            )
            clauses = [FolderShare.recipient_user_id == current_user.id]
            if team_ids:
                clauses.append(FolderShare.team_id.in_(team_ids))
            shared_folder_ids = {
                row for row in self.db.scalars(select(FolderShare.folder_id).where(or_(*clauses))).all()
            }
            owned_ids = {f.id for f in owned}
            for fid in shared_folder_ids - owned_ids:
                shared_folder = self.folder_repo.get_by_id(fid)
                if shared_folder:
                    results.append(self._to_response(shared_folder, is_shared=True))

        return results

    def delete_folder(self, current_user: User, folder_id: str) -> None:
        folder = self.folder_repo.get_by_id(folder_id)
        if not folder:
            raise ResourceNotFoundError("Folder not found.")
        if folder.owner_id != current_user.id:
            raise AuthorizationError("You do not have permission to delete this folder.")
        if self.folder_repo.count_files_in_folder(folder.id) > 0:
            raise ConflictError("Folder contains active files. Move or delete files before deleting the folder.")
        self.folder_repo.delete(folder)
        self.db.commit()

    def _share_to_response(self, fs: FolderShare) -> FolderShareResponse:
        return FolderShareResponse(
            id=fs.id,
            folder_id=fs.folder_id,
            folder_name=fs.folder.name if fs.folder else "",
            shared_by=fs.shared_by,
            recipient_user_id=fs.recipient_user_id,
            recipient_email=fs.recipient.email if fs.recipient else None,
            recipient_name=fs.recipient.full_name if fs.recipient else None,
            team_id=fs.team_id,
            team_name=fs.team.name if fs.team else None,
            permission_level=fs.permission_level,
            expires_at=fs.expires_at,
            created_at=fs.created_at,
        )

    def share_folder(
        self, current_user: User, folder_id: str, payload: FolderShareCreateRequest
    ) -> FolderShareResponse:
        if current_user.role and current_user.role.name == RoleName.SUPER_ADMIN.value:
            raise AuthorizationError(
                "Platform Administrators cannot share folders. Admins only monitor and control platform access."
            )
        if current_user.role and current_user.role.name == RoleName.GUEST.value:
            raise AuthorizationError("Guest accounts cannot share folders.")
        folder = self.folder_repo.get_by_id(folder_id)
        if not folder:
            raise ResourceNotFoundError("Folder not found.")
        if folder.owner_id != current_user.id:
            raise AuthorizationError("Only the folder owner can share this folder.")
        if not payload.recipient_email and not payload.team_id:
            raise ValidationError("Provide either recipient_email or team_id.")

        recipient_id = None
        team_id = None
        if payload.recipient_email:
            recipient = self.user_repo.get_by_email(payload.recipient_email.strip().lower())
            if not recipient:
                raise ResourceNotFoundError("Recipient user not found.")
            if recipient.id == current_user.id:
                raise ValidationError("You already own this folder.")
            recipient_id = recipient.id
            self.notifications.create_notification(
                user_id=recipient.id,
                category="SHARE",
                title="Folder shared with you",
                message=f"{current_user.full_name} shared the folder '{folder.name}' with you ({payload.permission_level.value}).",
                resource_type="folder",
                resource_id=folder.id,
                recipient_email=recipient.email,
                send_email=True,
            )
        if payload.team_id:
            team = self.db.get(Team, payload.team_id)
            if not team:
                raise ResourceNotFoundError("Team not found.")
            team_id = team.id

        share = FolderShare(
            folder_id=folder.id,
            shared_by=current_user.id,
            recipient_user_id=recipient_id,
            team_id=team_id,
            permission_level=payload.permission_level.value,
            expires_at=payload.expires_at,
        )
        self.db.add(share)
        self.db.commit()
        self.db.refresh(share)
        return self._share_to_response(share)

    def list_folder_shares(self, current_user: User, folder_id: str) -> list[FolderShareResponse]:
        folder = self.folder_repo.get_by_id(folder_id)
        if not folder:
            raise ResourceNotFoundError("Folder not found.")
        if folder.owner_id != current_user.id:
            raise AuthorizationError("Only the folder owner can view folder shares.")
        shares = list(
            self.db.scalars(
                select(FolderShare)
                .where(FolderShare.folder_id == folder.id)
                .order_by(FolderShare.created_at.desc())
            ).all()
        )
        return [self._share_to_response(s) for s in shares]

    def revoke_folder_share(self, current_user: User, folder_id: str, share_id: str) -> None:
        folder = self.folder_repo.get_by_id(folder_id)
        if not folder:
            raise ResourceNotFoundError("Folder not found.")
        if folder.owner_id != current_user.id:
            raise AuthorizationError("Only the folder owner can revoke folder shares.")
        share = self.db.scalar(
            select(FolderShare).where(
                FolderShare.id == share_id,
                FolderShare.folder_id == folder.id,
            )
        )
        if not share:
            raise ResourceNotFoundError("Folder share not found.")
        self.db.delete(share)
        self.db.commit()
