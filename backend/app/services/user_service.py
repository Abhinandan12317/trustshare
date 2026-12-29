from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLES, RoleName
from app.core.exceptions import AuthorizationError, ConflictError, ResourceNotFoundError, ValidationError
from app.database.seed import seed_roles
from app.models.role import Role
from app.models.role_request import RoleRequest
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import (
    RoleRequestCreate,
    RoleRequestResponse,
    RoleRequestReviewRequest,
    RoleResponse,
    UserResponse,
    UserRoleUpdateRequest,
    UserSearchItem,
    UserStatusUpdateRequest,
    UserUpdateRequest,
)
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService

REQUESTABLE_ROLES = {RoleName.ORGANIZATION_ADMIN.value, RoleName.MANAGER.value}


class UserService:
    def __init__(self, db: Session, audit_service: AuditService | None = None) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.audit = audit_service or AuditService()
        self.notifications = NotificationService(db)

    def to_user_response(self, user: User) -> UserResponse:
        used = self.user_repo.get_storage_used(user.id)
        return UserResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            is_active=user.is_active,
            is_verified=user.is_verified,
            mfa_enabled=bool(user.mfa_enabled),
            oauth_provider=user.oauth_provider,
            storage_quota_bytes=user.storage_quota_bytes,
            storage_used_bytes=used,
            role=RoleResponse(
                id=user.role.id,
                name=user.role.name,
                description=user.role.description,
            ),
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    def update_profile(
        self,
        current_user: User,
        payload: UserUpdateRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserResponse:
        old_name = current_user.full_name
        current_user.full_name = payload.full_name.strip()
        self.db.commit()
        self.db.refresh(current_user)
        self.audit.log_event(
            action="PROFILE_UPDATED",
            actor_id=current_user.id,
            actor_email=current_user.email,
            resource_type="user",
            resource_id=current_user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"from_name": old_name, "to_name": current_user.full_name},
        )
        return self.to_user_response(current_user)

    def search_collaborators(self, query: str, current_user: User) -> list[UserSearchItem]:
        users = self.user_repo.search_collaborators(query=query, exclude_user_id=current_user.id, limit=12)
        return [
            UserSearchItem(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                role_name=u.role.name,
            )
            for u in users
        ]

    def list_roles(self, current_user: User) -> list[RoleResponse]:
        seed_roles(self.db)
        if current_user.role.name not in ADMIN_ROLES:
            raise AuthorizationError("Administrator privileges required to view system roles.")
        return [RoleResponse.model_validate(r) for r in self.user_repo.list_roles()]

    def list_users(
        self, current_user: User, search: str | None = None, page: int = 1, page_size: int = 25
    ) -> tuple[list[UserResponse], int]:
        if current_user.role.name not in ADMIN_ROLES:
            raise AuthorizationError("Administrator privileges required to list users.")
        skip = (page - 1) * page_size
        users, total = self.user_repo.list_users(search=search, skip=skip, limit=page_size)
        return [self.to_user_response(u) for u in users], total

    def update_user_role(
        self,
        current_user: User,
        target_user_id: str,
        payload: UserRoleUpdateRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserResponse:
        if current_user.role.name not in ADMIN_ROLES:
            raise AuthorizationError("Administrator privileges required to change user roles.")
        if target_user_id == current_user.id:
            raise ConflictError("You cannot modify your own role.")

        target_user = self.user_repo.get_by_id(target_user_id)
        if not target_user:
            raise ResourceNotFoundError("User not found.")

        new_role = self.user_repo.get_role_by_id(payload.role_id)
        if not new_role:
            raise ResourceNotFoundError("Target role not found.")

        if (
            new_role.name in {
                RoleName.SUPER_ADMIN.value,
                RoleName.ORGANIZATION_ADMIN.value,
                RoleName.MANAGER.value,
            }
            or target_user.role.name == RoleName.SUPER_ADMIN.value
        ) and current_user.role.name != RoleName.SUPER_ADMIN.value:
            raise AuthorizationError(
                "Only a Super Admin can assign Organization Admin, Manager, or Super Admin roles."
            )

        previous_role = target_user.role.name
        target_user.role_id = new_role.id
        self.db.commit()
        refreshed = self.user_repo.get_by_id(target_user.id) or target_user

        self.audit.log_event(
            action="USER_ROLE_UPDATED",
            actor_id=current_user.id,
            actor_email=current_user.email,
            resource_type="user",
            resource_id=target_user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"from": previous_role, "to": new_role.name},
        )
        self.notifications.create_notification(
            user_id=target_user.id,
            category="ADMIN",
            title="Account role updated",
            message=f"An administrator updated your role from {previous_role} to {new_role.name}.",
            resource_type="user",
            resource_id=target_user.id,
            recipient_email=target_user.email,
            send_email=True,
        )
        return self.to_user_response(refreshed)

    def _to_role_request_response(self, req: RoleRequest) -> RoleRequestResponse:
        user = req.user or self.user_repo.get_by_id(req.user_id)
        reviewer = req.reviewer or (self.user_repo.get_by_id(req.reviewed_by) if req.reviewed_by else None)
        return RoleRequestResponse(
            id=req.id,
            user_id=req.user_id,
            user_name=user.full_name if user else "Unknown",
            user_email=user.email if user else "",
            current_role=user.role.name if user and user.role else "Employee",
            requested_role=req.requested_role,
            reason=req.reason,
            status=req.status,
            reviewed_by=req.reviewed_by,
            reviewer_name=reviewer.full_name if reviewer else None,
            review_note=req.review_note,
            created_at=req.created_at,
            reviewed_at=req.reviewed_at,
        )

    def create_role_request(
        self,
        current_user: User,
        payload: RoleRequestCreate,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RoleRequestResponse:
        target_role_name = payload.requested_role.strip()
        if target_role_name not in REQUESTABLE_ROLES:
            raise ValidationError("Only 'Organization Admin' or 'Manager' roles can be requested.")
        if current_user.role.name == target_role_name:
            raise ConflictError(f"You already hold the {target_role_name} role.")
        if current_user.role.name == RoleName.SUPER_ADMIN.value:
            raise ConflictError("Super Admin already has full platform privileges.")

        existing = self.db.scalar(
            select(RoleRequest).where(
                RoleRequest.user_id == current_user.id,
                RoleRequest.status == "PENDING",
            )
        )
        if existing:
            raise ConflictError(
                f"You already have a pending request for {existing.requested_role}. Wait for admin review."
            )

        req = RoleRequest(
            user_id=current_user.id,
            requested_role=target_role_name,
            reason=payload.reason.strip() if payload.reason else None,
            status="PENDING",
        )
        self.db.add(req)
        self.db.commit()
        self.db.refresh(req)

        self.audit.log_event(
            action="ROLE_REQUEST_CREATED",
            actor_id=current_user.id,
            actor_email=current_user.email,
            resource_type="role_request",
            resource_id=req.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"requested_role": target_role_name},
        )
        # Notify all active Super Admins
        admins = self.db.execute(
            select(User.id, User.email)
            .join(Role, User.role_id == Role.id)
            .where(Role.name == RoleName.SUPER_ADMIN.value, User.is_active.is_(True))
        ).all()
        self.notifications.notify_admins(
            admin_users=[(row[0], row[1]) for row in admins],
            category="ADMIN",
            title=f"New role request: {target_role_name}",
            message=f"{current_user.full_name} ({current_user.email}) requested the {target_role_name} role.",
            resource_type="role_request",
            resource_id=req.id,
        )
        return self._to_role_request_response(req)

    def list_my_role_requests(self, current_user: User) -> list[RoleRequestResponse]:
        rows = list(
            self.db.scalars(
                select(RoleRequest)
                .where(RoleRequest.user_id == current_user.id)
                .order_by(RoleRequest.created_at.desc())
            ).all()
        )
        return [self._to_role_request_response(r) for r in rows]

    def list_all_role_requests(
        self, current_user: User, status_filter: str | None = None
    ) -> list[RoleRequestResponse]:
        if current_user.role.name != RoleName.SUPER_ADMIN.value:
            raise AuthorizationError("Only a Super Admin can review role requests.")
        stmt = select(RoleRequest)
        if status_filter and status_filter.upper() != "ALL":
            stmt = stmt.where(RoleRequest.status == status_filter.upper())
        rows = list(self.db.scalars(stmt.order_by(RoleRequest.created_at.desc())).all())
        return [self._to_role_request_response(r) for r in rows]

    def review_role_request(
        self,
        admin: User,
        request_id: str,
        payload: RoleRequestReviewRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RoleRequestResponse:
        if admin.role.name != RoleName.SUPER_ADMIN.value:
            raise AuthorizationError("Only a Super Admin can approve or reject role requests.")
        req = self.db.get(RoleRequest, request_id)
        if not req:
            raise ResourceNotFoundError("Role request not found.")
        if req.status != "PENDING":
            raise ConflictError(f"This role request has already been {req.status.lower()}.")

        decision = payload.decision.upper()
        req.status = decision
        req.reviewed_by = admin.id
        req.review_note = payload.review_note.strip() if payload.review_note else None
        req.reviewed_at = datetime.now(timezone.utc)

        target_user = self.user_repo.get_by_id(req.user_id)
        if decision == "APPROVED" and target_user:
            roles = seed_roles(self.db)
            new_role = roles.get(req.requested_role)
            if new_role:
                target_user.role_id = new_role.id

        self.db.commit()
        self.db.refresh(req)

        self.audit.log_event(
            action=f"ROLE_REQUEST_{decision}",
            actor_id=admin.id,
            actor_email=admin.email,
            resource_type="role_request",
            resource_id=req.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "target_user_id": req.user_id,
                "requested_role": req.requested_role,
                "decision": decision,
            },
        )
        if target_user:
            self.notifications.create_notification(
                user_id=target_user.id,
                category="ADMIN",
                title=f"Role request {decision.lower()}",
                message=(
                    f"Your request for {req.requested_role} was {decision.lower()} by {admin.full_name}."
                    + (f" Note: {req.review_note}" if req.review_note else "")
                ),
                resource_type="role_request",
                resource_id=req.id,
                recipient_email=target_user.email,
                send_email=True,
            )
        return self._to_role_request_response(req)

    def update_user_status(
        self,
        current_user: User,
        target_user_id: str,
        payload: UserStatusUpdateRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserResponse:
        if current_user.role.name not in ADMIN_ROLES:
            raise AuthorizationError("Administrator privileges required to update account status.")
        if target_user_id == current_user.id:
            raise ConflictError("You cannot deactivate your own account.")

        target_user = self.user_repo.get_by_id(target_user_id)
        if not target_user:
            raise ResourceNotFoundError("User not found.")

        if (
            target_user.role.name == RoleName.SUPER_ADMIN.value
            and current_user.role.name != RoleName.SUPER_ADMIN.value
        ):
            raise AuthorizationError("Only a Super Admin can modify another Super Admin's status.")

        target_user.is_active = payload.is_active
        self.db.commit()
        refreshed = self.user_repo.get_by_id(target_user.id) or target_user

        action = "USER_REACTIVATED" if payload.is_active else "USER_SUSPENDED"
        self.audit.log_event(
            action=action,
            actor_id=current_user.id,
            actor_email=current_user.email,
            resource_type="user",
            resource_id=target_user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"is_active": payload.is_active},
        )
        self.notifications.create_notification(
            user_id=target_user.id,
            category="ADMIN",
            title="Account status updated",
            message=(
                "Your TrustShare account has been reactivated."
                if payload.is_active
                else "Your TrustShare account has been suspended by an administrator."
            ),
            resource_type="user",
            resource_id=target_user.id,
            recipient_email=target_user.email,
            send_email=True,
        )
        return self.to_user_response(refreshed)
