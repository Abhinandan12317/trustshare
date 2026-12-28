from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.constants import PermissionLevel


class FolderCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    parent_folder_id: str | None = None


class FolderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_folder_id: str | None = None
    move_to_root: bool = False


class FolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    owner_id: str
    parent_folder_id: str | None
    created_at: datetime
    file_count: int = 0
    is_shared: bool = False


class FolderShareCreateRequest(BaseModel):
    recipient_email: EmailStr | None = None
    team_id: str | None = None
    permission_level: PermissionLevel = PermissionLevel.VIEWER
    expires_at: datetime | None = None


class FolderShareResponse(BaseModel):
    id: str
    folder_id: str
    folder_name: str
    shared_by: str | None
    recipient_user_id: str | None
    recipient_email: str | None = None
    recipient_name: str | None = None
    team_id: str | None
    team_name: str | None = None
    permission_level: str
    expires_at: datetime | None
    created_at: datetime
