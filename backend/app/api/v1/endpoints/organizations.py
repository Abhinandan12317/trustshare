import re
import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLES, FileStatus, PermissionLevel, RoleName
from app.core.dependencies import get_current_user
from app.core.exceptions import (
    AuthorizationError,
    ConflictError,
    ResourceNotFoundError,
    ValidationError,
)
from app.database.postgres import get_db
from app.models.file import File
from app.models.organization import (
    Organization,
    OrganizationMember,
    Team,
    TeamFileShare,
    TeamMember,
)
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.user import UserSearchItem
from app.schemas.organization import (
    OrganizationCreateRequest,
    OrganizationMemberAddRequest,
    OrganizationMemberResponse,
    OrganizationMemberRoleUpdateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    TeamCreateRequest,
    TeamFileShareCreateRequest,
    TeamFileShareResponse,
    TeamMemberAddRequest,
    TeamMemberResponse,
    TeamMemberRoleUpdateRequest,
    TeamResponse,
    TeamUpdateRequest,
)
from app.services.activity_service import ActivityService
from app.services.notification_service import NotificationService
from app.utils.file_validation import extract_client_meta

router = APIRouter(prefix="/organizations", tags=["Organizations & Teams"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "org"
    return f"{base[:64]}-{uuid.uuid4().hex[:6]}"


def _get_membership(db: Session, org_id: str, user_id: str) -> OrganizationMember | None:
    return db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user_id,
        )
    )


def _require_org_member(db: Session, org_id: str, user: User) -> tuple[Organization, OrganizationMember]:
    if user.role and user.role.name == RoleName.SUPER_ADMIN.value:
        raise AuthorizationError("Platform Administrators are not members of organizations.")
    org = db.get(Organization, org_id)
    if not org or not org.is_active:
        raise ResourceNotFoundError("Organization not found.")
    membership = _get_membership(db, org_id, user.id)
    if not membership:
        raise AuthorizationError("You are not a member of this organization.")
    return org, membership


def _require_org_admin(db: Session, org_id: str, user: User) -> Organization:
    org, membership = _require_org_member(db, org_id, user)
    if membership.org_role in {"OWNER", "ADMIN"}:
        return org
    raise AuthorizationError("Organization admin permissions are required.")


def _to_org_response(db: Session, org: Organization, user_id: str) -> OrganizationResponse:
    member_count = int(
        db.scalar(
            select(func.count(OrganizationMember.id)).where(OrganizationMember.organization_id == org.id)
        )
        or 0
    )
    team_count = int(
        db.scalar(select(func.count(Team.id)).where(Team.organization_id == org.id)) or 0
    )
    m = _get_membership(db, org.id, user_id)
    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        description=org.description,
        owner_id=org.owner_id,
        storage_quota_bytes=org.storage_quota_bytes,
        is_active=org.is_active,
        member_count=member_count,
        team_count=team_count,
        my_role=m.org_role if m else "ADMIN",
        created_at=org.created_at,
        updated_at=org.updated_at,
    )


def _to_team_response(db: Session, team: Team) -> TeamResponse:
    member_count = int(
        db.scalar(select(func.count(TeamMember.id)).where(TeamMember.team_id == team.id)) or 0
    )
    shared_file_count = int(
        db.scalar(select(func.count(TeamFileShare.id)).where(TeamFileShare.team_id == team.id)) or 0
    )
    return TeamResponse(
        id=team.id,
        organization_id=team.organization_id,
        name=team.name,
        description=team.description,
        member_count=member_count,
        shared_file_count=shared_file_count,
        created_at=team.created_at,
        updated_at=team.updated_at,
    )


@router.post("/", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    role_name = current_user.role.name if current_user.role else ""
    if role_name != RoleName.ORGANIZATION_ADMIN.value:
        raise AuthorizationError("Only Organization Admins can create organizations.")
    org = Organization(
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        description=payload.description.strip() if payload.description else None,
        owner_id=current_user.id,
        storage_quota_bytes=payload.storage_quota_bytes or 10 * 1024 * 1024 * 1024,
    )
    db.add(org)
    db.flush()
    db.add(
        OrganizationMember(
            organization_id=org.id,
            user_id=current_user.id,
            org_role="OWNER",
        )
    )
    db.commit()
    db.refresh(org)

    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ORGANIZATION_CREATED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="organization",
        resource_id=org.id,
        ip_address=ip,
        user_agent=ua,
        details={"name": org.name},
    )
    return _to_org_response(db, org, current_user.id)


@router.get("/", response_model=list[OrganizationResponse])
def list_organizations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrganizationResponse]:
    if current_user.role and current_user.role.name == RoleName.SUPER_ADMIN.value:
        return []
    org_ids = list(
        db.scalars(
            select(OrganizationMember.organization_id).where(OrganizationMember.user_id == current_user.id)
        ).all()
    )
    if not org_ids:
        return []
    orgs = list(
        db.scalars(
            select(Organization)
            .where(Organization.id.in_(org_ids), Organization.is_active.is_(True))
            .order_by(Organization.created_at.desc())
        ).all()
    )
    return [_to_org_response(db, o, current_user.id) for o in orgs]


@router.get("/{org_id}", response_model=OrganizationResponse)
def get_organization(
    org_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    org, _ = _require_org_member(db, org_id, current_user)
    return _to_org_response(db, org, current_user.id)


@router.patch("/{org_id}", response_model=OrganizationResponse)
def update_organization(
    org_id: str,
    payload: OrganizationUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    org = _require_org_admin(db, org_id, current_user)
    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.description is not None:
        org.description = payload.description.strip() or None
    db.commit()
    db.refresh(org)

    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ORGANIZATION_UPDATED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="organization",
        resource_id=org.id,
        ip_address=ip,
        user_agent=ua,
        details={"name": org.name},
    )
    return _to_org_response(db, org, current_user.id)


# --- Organization Members ---


@router.get("/{org_id}/members", response_model=list[OrganizationMemberResponse])
def list_org_members(
    org_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrganizationMemberResponse]:
    _require_org_member(db, org_id, current_user)
    rows = db.scalars(
        select(OrganizationMember)
        .where(OrganizationMember.organization_id == org_id)
        .order_by(OrganizationMember.joined_at.asc())
    ).all()
    results = []
    for m in rows:
        user = db.get(User, m.user_id)
        if user and (not user.role or user.role.name != RoleName.SUPER_ADMIN.value):
            results.append(
                OrganizationMemberResponse(
                    id=m.id,
                    user_id=m.user_id,
                    full_name=user.full_name,
                    email=user.email,
                    org_role=m.org_role,
                    joined_at=m.joined_at,
                )
            )
    return results


@router.get("/{org_id}/member-candidates", response_model=list[UserSearchItem])
def search_org_member_candidates(
    org_id: str,
    q: str = Query(default="", max_length=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UserSearchItem]:
    """Search active non-Super-Admin users by name or email who are not yet in this organization."""
    _require_org_admin(db, org_id, current_user)
    existing_ids = set(
        db.scalars(
            select(OrganizationMember.user_id).where(OrganizationMember.organization_id == org_id)
        ).all()
    )
    stmt = select(User).where(User.is_active.is_(True))
    if q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(User.full_name.ilike(term) | User.email.ilike(term))
    users = db.scalars(stmt.order_by(User.full_name.asc()).limit(25)).all()
    return [
        UserSearchItem(
            id=u.id,
            full_name=u.full_name,
            email=u.email,
            role_name=u.role.name if u.role else "Employee",
        )
        for u in users
        if u.id not in existing_ids and (not u.role or u.role.name != RoleName.SUPER_ADMIN.value)
    ][:12]


@router.post("/{org_id}/members", response_model=OrganizationMemberResponse, status_code=status.HTTP_201_CREATED)
def add_org_member(
    org_id: str,
    payload: OrganizationMemberAddRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    org = _require_org_admin(db, org_id, current_user)
    target = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not target:
        raise ResourceNotFoundError("No TrustShare user found with that email.")
    if target.role and target.role.name == RoleName.SUPER_ADMIN.value:
        raise ValidationError("Platform Administrators cannot be added to an organization.")
    existing = _get_membership(db, org_id, target.id)
    if existing:
        raise ConflictError("User is already a member of this organization.")

    member = OrganizationMember(
        organization_id=org_id,
        user_id=target.id,
        org_role=payload.org_role,
    )
    db.add(member)
    db.commit()
    db.refresh(member)

    NotificationService(db).create_notification(
        user_id=target.id,
        category="ADMIN",
        title="Added to organization",
        message=f"You were added to '{org.name}' as {payload.org_role}.",
        resource_type="organization",
        resource_id=org.id,
        recipient_email=target.email,
        send_email=True,
    )
    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ORGANIZATION_MEMBER_ADDED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="organization",
        resource_id=org.id,
        ip_address=ip,
        user_agent=ua,
        details={"member_email": target.email, "org_role": payload.org_role},
    )
    return OrganizationMemberResponse(
        id=member.id,
        user_id=target.id,
        full_name=target.full_name,
        email=target.email,
        org_role=member.org_role,
        joined_at=member.joined_at,
    )


@router.patch("/{org_id}/members/{user_id}", response_model=OrganizationMemberResponse)
def update_org_member_role(
    org_id: str,
    user_id: str,
    payload: OrganizationMemberRoleUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    org = _require_org_admin(db, org_id, current_user)
    if user_id == org.owner_id:
        raise ValidationError("Cannot change the organization owner's role.")
    member = _get_membership(db, org_id, user_id)
    if not member:
        raise ResourceNotFoundError("Organization member not found.")
    old_role = member.org_role
    member.org_role = payload.org_role
    db.commit()
    db.refresh(member)

    target = db.get(User, user_id)
    if target:
        NotificationService(db).create_notification(
            user_id=target.id,
            category="ADMIN",
            title="Organization role updated",
            message=f"Your role in '{org.name}' was updated from {old_role} to {payload.org_role}.",
            resource_type="organization",
            resource_id=org.id,
        )
    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ORGANIZATION_MEMBER_ROLE_UPDATED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="organization",
        resource_id=org.id,
        ip_address=ip,
        user_agent=ua,
        details={"target_user_id": user_id, "from": old_role, "to": payload.org_role},
    )
    return OrganizationMemberResponse(
        id=member.id,
        user_id=user_id,
        full_name=target.full_name if target else "Unknown",
        email=target.email if target else "",
        org_role=member.org_role,
        joined_at=member.joined_at,
    )


@router.delete("/{org_id}/members/{user_id}", response_model=MessageResponse)
def remove_org_member(
    org_id: str,
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    org = _require_org_admin(db, org_id, current_user)
    if user_id == org.owner_id:
        raise ValidationError("Cannot remove the organization owner.")
    member = _get_membership(db, org_id, user_id)
    if not member:
        raise ResourceNotFoundError("Organization member not found.")
    db.delete(member)
    db.commit()
    return MessageResponse(message="Member removed from organization.")


# --- Teams ---


@router.post("/{org_id}/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(
    org_id: str,
    payload: TeamCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeamResponse:
    role_name = current_user.role.name if current_user.role else ""
    if role_name not in {RoleName.ORGANIZATION_ADMIN.value, RoleName.MANAGER.value}:
        raise AuthorizationError("Only Organization Admins or Managers can create teams.")
    # Both Organization Admins and Managers must belong to the organization to create a team in it
    _require_org_member(db, org_id, current_user)
    dup = db.scalar(
        select(Team).where(Team.organization_id == org_id, Team.name == payload.name.strip())
    )
    if dup:
        raise ConflictError(f"A team named '{payload.name.strip()}' already exists in this organization.")

    team = Team(
        organization_id=org_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        created_by=current_user.id,
    )
    db.add(team)
    db.flush()
    db.add(TeamMember(team_id=team.id, user_id=current_user.id, team_role="LEAD"))
    db.commit()
    db.refresh(team)

    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="TEAM_CREATED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="team",
        resource_id=team.id,
        ip_address=ip,
        user_agent=ua,
        details={"organization_id": org_id, "team_name": team.name},
    )
    return _to_team_response(db, team)


@router.get("/{org_id}/teams", response_model=list[TeamResponse])
def list_teams(
    org_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeamResponse]:
    _require_org_member(db, org_id, current_user)
    teams = db.scalars(
        select(Team).where(Team.organization_id == org_id).order_by(Team.created_at.desc())
    ).all()
    return [_to_team_response(db, t) for t in teams]


@router.patch("/{org_id}/teams/{team_id}", response_model=TeamResponse)
def update_team(
    org_id: str,
    team_id: str,
    payload: TeamUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeamResponse:
    _require_org_admin(db, org_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    if payload.name is not None:
        team.name = payload.name.strip()
    if payload.description is not None:
        team.description = payload.description.strip() or None
    db.commit()
    db.refresh(team)
    return _to_team_response(db, team)


@router.delete("/{org_id}/teams/{team_id}", response_model=MessageResponse)
def delete_team(
    org_id: str,
    team_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    _require_org_admin(db, org_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    db.delete(team)
    db.commit()
    return MessageResponse(message="Team deleted successfully.")


# --- Team Members ---


@router.get("/{org_id}/teams/{team_id}/members", response_model=list[TeamMemberResponse])
def list_team_members(
    org_id: str,
    team_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeamMemberResponse]:
    _require_org_member(db, org_id, current_user)
    rows = db.scalars(select(TeamMember).where(TeamMember.team_id == team_id)).all()
    results = []
    for tm in rows:
        user = db.get(User, tm.user_id)
        if user and (not user.role or user.role.name != RoleName.SUPER_ADMIN.value):
            results.append(
                TeamMemberResponse(
                    id=tm.id,
                    user_id=tm.user_id,
                    full_name=user.full_name,
                    email=user.email,
                    team_role=tm.team_role,
                    joined_at=tm.joined_at,
                )
            )
    return results


def _require_team_manager(db: Session, org_id: str, team_id: str, user: User) -> None:
    _, membership = _require_org_member(db, org_id, user)
    if membership.org_role in {"OWNER", "ADMIN"}:
        return
    if user.role and user.role.name == RoleName.MANAGER.value:
        tm = db.scalar(
            select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user.id)
        )
        if tm and tm.team_role == "LEAD":
            return
    raise AuthorizationError("Organization admin or team lead permissions are required.")


@router.get("/{org_id}/teams/{team_id}/member-candidates", response_model=list[UserSearchItem])
def search_team_member_candidates(
    org_id: str,
    team_id: str,
    q: str = Query(default="", max_length=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UserSearchItem]:
    """Search organization members by name or email who are not yet in this team."""
    _require_team_manager(db, org_id, team_id, current_user)
    org_member_ids = set(
        db.scalars(
            select(OrganizationMember.user_id).where(OrganizationMember.organization_id == org_id)
        ).all()
    )
    team_member_ids = set(
        db.scalars(select(TeamMember.user_id).where(TeamMember.team_id == team_id)).all()
    )
    eligible_ids = org_member_ids - team_member_ids
    if not eligible_ids:
        return []
    stmt = select(User).where(User.id.in_(eligible_ids), User.is_active.is_(True))
    if q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(User.full_name.ilike(term) | User.email.ilike(term))
    users = db.scalars(stmt.order_by(User.full_name.asc()).limit(12)).all()
    return [
        UserSearchItem(
            id=u.id,
            full_name=u.full_name,
            email=u.email,
            role_name=u.role.name if u.role else "Employee",
        )
        for u in users
        if not u.role or u.role.name != RoleName.SUPER_ADMIN.value
    ]


@router.post("/{org_id}/teams/{team_id}/members", response_model=TeamMemberResponse, status_code=status.HTTP_201_CREATED)
def add_team_member(
    org_id: str,
    team_id: str,
    payload: TeamMemberAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeamMemberResponse:
    _require_team_manager(db, org_id, team_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    target = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not target:
        raise ResourceNotFoundError("No TrustShare user found with that email.")
    if target.role and target.role.name == RoleName.SUPER_ADMIN.value:
        raise ValidationError("Platform Administrators cannot be added to a team.")
    # Ensure user is also an org member
    if not _get_membership(db, org_id, target.id):
        db.add(OrganizationMember(organization_id=org_id, user_id=target.id, org_role="MEMBER"))
    existing = db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == target.id)
    )
    if existing:
        raise ConflictError("User is already in this team.")
    tm = TeamMember(team_id=team_id, user_id=target.id, team_role=payload.team_role)
    db.add(tm)
    db.commit()
    db.refresh(tm)
    NotificationService(db).create_notification(
        user_id=target.id,
        category="SHARE",
        title="Added to team",
        message=f"You were added to team '{team.name}'.",
        resource_type="team",
        resource_id=team.id,
    )
    return TeamMemberResponse(
        id=tm.id,
        user_id=target.id,
        full_name=target.full_name,
        email=target.email,
        team_role=tm.team_role,
        joined_at=tm.joined_at,
    )


@router.patch("/{org_id}/teams/{team_id}/members/{user_id}", response_model=TeamMemberResponse)
def update_team_member_role(
    org_id: str,
    team_id: str,
    user_id: str,
    payload: TeamMemberRoleUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeamMemberResponse:
    _require_org_admin(db, org_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    tm = db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
    )
    if not tm:
        raise ResourceNotFoundError("Team member not found.")
    old_role = tm.team_role
    tm.team_role = payload.team_role
    db.commit()
    db.refresh(tm)

    target = db.get(User, user_id)
    if target:
        NotificationService(db).create_notification(
            user_id=target.id,
            category="SHARE",
            title="Team role updated",
            message=f"Your role in team '{team.name}' was updated from {old_role} to {payload.team_role}.",
            resource_type="team",
            resource_id=team.id,
        )
    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="TEAM_MEMBER_ROLE_UPDATED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="team",
        resource_id=team.id,
        ip_address=ip,
        user_agent=ua,
        details={"target_user_id": user_id, "from": old_role, "to": payload.team_role},
    )
    return TeamMemberResponse(
        id=tm.id,
        user_id=user_id,
        full_name=target.full_name if target else "Unknown",
        email=target.email if target else "",
        team_role=tm.team_role,
        joined_at=tm.joined_at,
    )


@router.delete("/{org_id}/teams/{team_id}/members/{user_id}", response_model=MessageResponse)
def remove_team_member(
    org_id: str,
    team_id: str,
    user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    _require_org_admin(db, org_id, current_user)
    tm = db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
    )
    if not tm:
        raise ResourceNotFoundError("Team member not found.")
    db.delete(tm)
    db.commit()
    return MessageResponse(message="Member removed from team.")


# --- Team File Shares ---


@router.post("/{org_id}/teams/{team_id}/files", response_model=TeamFileShareResponse, status_code=status.HTTP_201_CREATED)
def share_file_with_team(
    org_id: str,
    team_id: str,
    payload: TeamFileShareCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeamFileShareResponse:
    if current_user.role and current_user.role.name == RoleName.SUPER_ADMIN.value:
        raise AuthorizationError(
            "Platform Administrators cannot share files. Admins only monitor and control platform access."
        )
    if current_user.role and current_user.role.name == RoleName.GUEST.value:
        raise AuthorizationError("Guest accounts cannot share files.")
    _require_org_member(db, org_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    file_obj = db.get(File, payload.file_id)
    if not file_obj or file_obj.status != FileStatus.AVAILABLE.value:
        raise ResourceNotFoundError("File not found.")
    if file_obj.owner_id != current_user.id:
        raise AuthorizationError("Only the file owner can share this file with a team.")

    existing = db.scalar(
        select(TeamFileShare).where(
            TeamFileShare.team_id == team_id,
            TeamFileShare.file_id == file_obj.id,
        )
    )
    if existing:
        existing.permission_level = payload.permission_level.value
        existing.expires_at = payload.expires_at
        share = existing
    else:
        share = TeamFileShare(
            team_id=team_id,
            file_id=file_obj.id,
            shared_by=current_user.id,
            permission_level=payload.permission_level.value,
            expires_at=payload.expires_at,
        )
        db.add(share)
    db.commit()
    db.refresh(share)

    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="TEAM_FILE_SHARED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="team",
        resource_id=team.id,
        ip_address=ip,
        user_agent=ua,
        details={
            "organization_id": org_id,
            "file_id": file_obj.id,
            "filename": file_obj.original_filename,
            "permission_level": payload.permission_level.value,
        },
    )
    return TeamFileShareResponse(
        id=share.id,
        team_id=share.team_id,
        file_id=file_obj.id,
        file_name=file_obj.original_filename,
        file_size=file_obj.file_size,
        file_category=file_obj.category,
        permission_level=share.permission_level,
        expires_at=share.expires_at,
        created_at=share.created_at,
    )


@router.get("/{org_id}/teams/{team_id}/files", response_model=list[TeamFileShareResponse])
def list_team_files(
    org_id: str,
    team_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeamFileShareResponse]:
    _require_org_member(db, org_id, current_user)
    rows = db.scalars(
        select(TeamFileShare)
        .where(TeamFileShare.team_id == team_id)
        .order_by(TeamFileShare.created_at.desc())
    ).all()
    results = []
    for s in rows:
        f = s.file
        if f and f.status == FileStatus.AVAILABLE.value:
            results.append(
                TeamFileShareResponse(
                    id=s.id,
                    team_id=s.team_id,
                    file_id=f.id,
                    file_name=f.original_filename,
                    file_size=f.file_size,
                    file_category=f.category,
                    permission_level=s.permission_level,
                    expires_at=s.expires_at,
                    created_at=s.created_at,
                )
            )
    return results


@router.delete("/{org_id}/teams/{team_id}/files/{share_id}", response_model=MessageResponse)
def revoke_team_file_share(
    org_id: str,
    team_id: str,
    share_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    _require_org_member(db, org_id, current_user)
    share = db.scalar(
        select(TeamFileShare).where(TeamFileShare.id == share_id, TeamFileShare.team_id == team_id)
    )
    if not share:
        raise ResourceNotFoundError("Team file share not found.")
    file_obj = db.get(File, share.file_id)
    if file_obj and file_obj.owner_id != current_user.id:
        _require_org_admin(db, org_id, current_user)
    db.delete(share)
    db.commit()
    return MessageResponse(message="Team file share revoked.")


# --- Organization & Team Activity Reports ---


@router.get("/{org_id}/activity")
def get_organization_activity(
    org_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    org, _ = _require_org_member(db, org_id, current_user)
    member_ids = set(
        db.scalars(
            select(OrganizationMember.user_id).where(OrganizationMember.organization_id == org_id)
        ).all()
    )
    team_ids = set(db.scalars(select(Team.id).where(Team.organization_id == org_id)).all())
    events, _ = ActivityService().query_events(page=1, page_size=200)
    filtered = [
        e
        for e in events
        if e.get("actor_id") in member_ids
        or e.get("resource_id") == org_id
        or e.get("resource_id") in team_ids
    ][:limit]
    return {"organization_id": org.id, "organization_name": org.name, "events": filtered}


@router.get("/{org_id}/teams/{team_id}/activity")
def get_team_activity(
    org_id: str,
    team_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _require_org_member(db, org_id, current_user)
    team = db.scalar(select(Team).where(Team.id == team_id, Team.organization_id == org_id))
    if not team:
        raise ResourceNotFoundError("Team not found.")
    member_ids = set(db.scalars(select(TeamMember.user_id).where(TeamMember.team_id == team_id)).all())
    shared_file_ids = set(
        db.scalars(select(TeamFileShare.file_id).where(TeamFileShare.team_id == team_id)).all()
    )
    events, _ = ActivityService().query_events(page=1, page_size=200)
    filtered = [
        e
        for e in events
        if e.get("resource_id") == team_id
        or e.get("resource_id") in shared_file_ids
        or e.get("actor_id") in member_ids
    ][:limit]
    return {"team_id": team.id, "team_name": team.name, "events": filtered}


@router.post("/{org_id}/files", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
def share_file_with_organization(
    org_id: str,
    payload: TeamFileShareCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Share an owned file with all members of the organization (Org Admin, Manager, Employee)."""
    from app.models.permission import FilePermission
    from app.models.share import Share

    if current_user.role and current_user.role.name == RoleName.SUPER_ADMIN.value:
        raise AuthorizationError(
            "Platform Administrators cannot share files. Admins only monitor and control platform access."
        )
    if current_user.role and current_user.role.name == RoleName.GUEST.value:
        raise AuthorizationError("Guest accounts cannot share files.")

    org, _ = _require_org_member(db, org_id, current_user)
    file_obj = db.get(File, payload.file_id)
    if not file_obj or file_obj.status != FileStatus.AVAILABLE.value:
        raise ResourceNotFoundError("File not found.")
    if file_obj.owner_id != current_user.id:
        raise AuthorizationError("Only the file owner can share this file with the organization.")

    member_ids = [
        uid
        for uid in db.scalars(
            select(OrganizationMember.user_id).where(OrganizationMember.organization_id == org_id)
        ).all()
        if uid != current_user.id
    ]
    shared_count = 0
    for uid in member_ids:
        target = db.get(User, uid)
        if not target or not target.is_active:
            continue
        effective_perm = (
            PermissionLevel.VIEWER.value
            if target.role and target.role.name == RoleName.GUEST.value
            else payload.permission_level.value
        )
        existing_share = db.scalar(
            select(Share).where(
                Share.file_id == file_obj.id,
                Share.recipient_id == uid,
                Share.is_revoked.is_(False),
            )
        )
        if existing_share:
            existing_share.permission_level = effective_perm
            existing_share.expires_at = payload.expires_at
        else:
            db.add(
                Share(
                    file_id=file_obj.id,
                    creator_id=current_user.id,
                    recipient_id=uid,
                    permission_level=effective_perm,
                    expires_at=payload.expires_at,
                )
            )
        existing_perm = db.scalar(
            select(FilePermission).where(
                FilePermission.file_id == file_obj.id,
                FilePermission.user_id == uid,
            )
        )
        if existing_perm:
            existing_perm.permission_level = effective_perm
        else:
            db.add(
                FilePermission(
                    file_id=file_obj.id,
                    user_id=uid,
                    permission_level=effective_perm,
                    granted_by=current_user.id,
                )
            )
        NotificationService(db).create_notification(
            user_id=uid,
            category="SHARE",
            title=f"Shared in {org.name}",
            message=f"{current_user.full_name} shared '{file_obj.original_filename}' with {org.name} ({effective_perm}).",
            resource_type="file",
            resource_id=file_obj.id,
        )
        shared_count += 1

    db.commit()
    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ORGANIZATION_FILE_SHARED",
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="organization",
        resource_id=org.id,
        ip_address=ip,
        user_agent=ua,
        details={
            "file_id": file_obj.id,
            "filename": file_obj.original_filename,
            "members_shared": shared_count,
            "permission_level": payload.permission_level.value,
        },
    )
    return MessageResponse(message=f"Shared '{file_obj.original_filename}' with {shared_count} member(s) in {org.name}.")
