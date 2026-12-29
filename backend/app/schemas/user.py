from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str
    email: EmailStr
    is_active: bool
    is_verified: bool
    mfa_enabled: bool = False
    oauth_provider: str | None = None
    storage_quota_bytes: int
    storage_used_bytes: int = 0
    role: RoleResponse
    created_at: datetime
    updated_at: datetime


class UserSearchItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str
    email: EmailStr
    role_name: str


class UserUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)


class UserRoleUpdateRequest(BaseModel):
    role_id: str


class UserStatusUpdateRequest(BaseModel):
    is_active: bool


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class RoleRequestCreate(BaseModel):
    requested_role: str = Field(..., description="Organization Admin or Manager")
    reason: str | None = Field(default=None, max_length=1000)


class RoleRequestReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    review_note: str | None = Field(default=None, max_length=1000)


class RoleRequestResponse(BaseModel):
    id: str
    user_id: str
    user_name: str
    user_email: str
    current_role: str
    requested_role: str
    reason: str | None
    status: str
    reviewed_by: str | None
    reviewer_name: str | None = None
    review_note: str | None
    created_at: datetime
    reviewed_at: datetime | None

