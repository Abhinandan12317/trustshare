from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.constants import PermissionLevel


class OrganizationCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    storage_quota_bytes: int | None = Field(default=None, ge=1024 * 1024)


class OrganizationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class OrganizationMemberAddRequest(BaseModel):
    email: EmailStr
    org_role: str = Field(default="MEMBER", pattern="^(ADMIN|MEMBER)$")


class OrganizationMemberRoleUpdateRequest(BaseModel):
    org_role: str = Field(..., pattern="^(ADMIN|MEMBER)$")


class OrganizationMemberResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    email: str
    org_role: str
    joined_at: datetime


class TeamCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class TeamUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class TeamMemberAddRequest(BaseModel):
    email: EmailStr
    team_role: str = Field(default="MEMBER", pattern="^(LEAD|MEMBER)$")


class TeamMemberRoleUpdateRequest(BaseModel):
    team_role: str = Field(..., pattern="^(LEAD|MEMBER)$")


class TeamMemberResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    email: str
    team_role: str
    joined_at: datetime


class TeamFileShareCreateRequest(BaseModel):
    file_id: str
    permission_level: PermissionLevel = PermissionLevel.VIEWER
    expires_at: datetime | None = None


class TeamFileShareResponse(BaseModel):
    id: str
    team_id: str
    file_id: str
    file_name: str
    file_size: int
    file_category: str
    permission_level: str
    expires_at: datetime | None
    created_at: datetime


class TeamResponse(BaseModel):
    id: str
    organization_id: str
    name: str
    description: str | None
    member_count: int = 0
    shared_file_count: int = 0
    created_at: datetime
    updated_at: datetime


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    description: str | None
    owner_id: str
    storage_quota_bytes: int
    is_active: bool
    member_count: int = 0
    team_count: int = 0
    my_role: str = "MEMBER"
    created_at: datetime
    updated_at: datetime
