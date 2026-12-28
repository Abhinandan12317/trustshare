import math

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import require_admin
from app.database.postgres import get_db
from app.models.encryption import EncryptionMetadata
from app.models.user import User
from app.schemas.common import PaginatedMeta, PaginatedResponse
from app.schemas.monitoring import SecurityAlertItem, SecurityAlertStatusUpdateRequest
from app.services.activity_service import ActivityService
from app.services.key_management_service import KeyManagementService
from app.services.security_alert_service import SecurityAlertService
from app.utils.file_validation import extract_client_meta

router = APIRouter(prefix="/security", tags=["Security Alerts"])


@router.get("/alerts", response_model=PaginatedResponse[SecurityAlertItem])
def list_security_alerts(
    status: str | None = Query(default=None, max_length=32),
    severity: str | None = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SecurityAlertItem]:
    items, total = SecurityAlertService(db).list_alerts(
        status=status,
        severity=severity,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return PaginatedResponse[SecurityAlertItem](
        items=[SecurityAlertItem.model_validate(i) for i in items],
        meta=PaginatedMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/alerts/{alert_id}", response_model=SecurityAlertItem)
def get_security_alert(
    alert_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityAlertItem:
    alert = SecurityAlertService(db).get_alert(alert_id)
    return SecurityAlertItem.model_validate(alert)


@router.patch("/alerts/{alert_id}/status", response_model=SecurityAlertItem)
def update_security_alert_status(
    alert_id: str,
    payload: SecurityAlertStatusUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityAlertItem:
    ip, _ua = extract_client_meta(request)
    alert = SecurityAlertService(db).update_alert_status(alert_id, payload.status, admin, ip_address=ip)
    return SecurityAlertItem.model_validate(alert)


@router.post("/alerts/{alert_id}/acknowledge", response_model=SecurityAlertItem)
def acknowledge_security_alert(
    alert_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityAlertItem:
    ip, _ua = extract_client_meta(request)
    alert = SecurityAlertService(db).update_alert_status(alert_id, "ACKNOWLEDGED", admin, ip_address=ip)
    return SecurityAlertItem.model_validate(alert)


@router.get("/key-status")
def get_encryption_key_status(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    kms = KeyManagementService()
    rows = db.execute(
        select(EncryptionMetadata.key_version, func.count(EncryptionMetadata.id)).group_by(
            EncryptionMetadata.key_version
        )
    ).all()
    version_counts = {str(ver): int(cnt) for ver, cnt in rows}
    total = sum(version_counts.values())
    pending_rotation = sum(cnt for ver, cnt in version_counts.items() if ver != kms.key_version)
    return {
        "key_provider": settings.KEY_PROVIDER,
        "active_key_version": kms.key_version,
        "previous_versions_configured": sorted(settings.get_previous_master_keys().keys()),
        "total_encrypted_objects": total,
        "pending_rotation_count": pending_rotation,
        "versions": version_counts,
    }


@router.post("/rotate-keys")
def rotate_encryption_keys(
    request: Request,
    dry_run: bool = Query(default=False),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Re-wrap DEKs from historical master key versions onto the active ENCRYPTION_KEY_VERSION."""
    kms = KeyManagementService()
    target_version = kms.key_version
    rows = list(
        db.scalars(
            select(EncryptionMetadata).where(EncryptionMetadata.key_version != target_version)
        ).all()
    )
    if dry_run:
        return {
            "dry_run": True,
            "target_key_version": target_version,
            "candidates": len(rows),
            "rotated": 0,
            "failed": 0,
        }

    rotated = 0
    failed = 0
    for meta in rows:
        try:
            new_wrapped, new_version = kms.rewrap_data_key(
                wrapped_dek=meta.wrapped_encryption_key,
                file_id=meta.file_id,
                old_key_version=meta.key_version,
            )
            meta.wrapped_encryption_key = new_wrapped
            meta.key_version = new_version
            rotated += 1
        except Exception:
            failed += 1

    if rotated > 0:
        db.commit()

    ip, ua = extract_client_meta(request)
    ActivityService().record(
        action="ENCRYPTION_KEYS_ROTATED",
        actor_id=admin.id,
        actor_email=admin.email,
        resource_type="encryption_keys",
        resource_id=target_version,
        ip_address=ip,
        user_agent=ua,
        details={"target_key_version": target_version, "rotated": rotated, "failed": failed},
    )
    return {
        "dry_run": False,
        "target_key_version": target_version,
        "candidates": len(rows),
        "rotated": rotated,
        "failed": failed,
    }
