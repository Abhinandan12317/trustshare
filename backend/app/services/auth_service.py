import json
import secrets
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import RoleName
from app.core.exceptions import AuthenticationError, AuthorizationError, ConflictError, ValidationError
from app.core.logging import logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from app.core.totp import (
    build_otpauth_uri,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_code,
)
from app.database.redis import redis_store
from app.database.seed import seed_roles
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import RoleResponse, UserResponse
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.security_alert_service import SecurityAlertService


class AuthService:
    def __init__(self, db: Session, audit_service: AuditService | None = None) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.audit = audit_service or AuditService()
        self.security_alerts = SecurityAlertService(db, self.audit.activity)
        self.notifications = NotificationService(db)

    def build_user_response(self, user: User) -> UserResponse:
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

    def _issue_tokens_for_user(
        self,
        user: User,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        access_token, _access_jti, expires_in = create_access_token(
            subject=user.id,
            role=user.role.name,
            email=user.email,
        )
        refresh_token, refresh_jti, refresh_ttl = create_refresh_token(subject=user.id)
        redis_store.store_refresh_jti(refresh_jti, user.id, refresh_ttl)

        self.audit.log_event(
            action="SESSION_CREATED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="session",
            resource_id=refresh_jti[:12],
            ip_address=ip_address,
            user_agent=user_agent,
            details={"expires_in_seconds": expires_in},
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=expires_in,
            user=self.build_user_response(user),
        )

    def register(
        self,
        payload: RegisterRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        normalized_email = payload.email.strip().lower()
        existing = self.user_repo.get_by_email(normalized_email)
        if existing:
            raise ConflictError("An account with this email address already exists.")

        validate_password_strength(payload.password)
        roles = seed_roles(self.db)

        # First registered account bootstraps Super Admin; all subsequent users default to Employee.
        is_first_user = self.user_repo.count_users() == 0
        default_role_name = RoleName.SUPER_ADMIN.value if is_first_user else RoleName.EMPLOYEE.value
        role = roles[default_role_name]

        user = User(
            full_name=payload.full_name.strip(),
            email=normalized_email,
            password_hash=hash_password(payload.password),
            role_id=role.id,
            is_active=True,
            is_verified=True,
        )
        self.user_repo.create(user)
        self.db.commit()
        user = self.user_repo.get_by_id(user.id) or user

        self.audit.log_event(
            action="USER_REGISTERED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"assigned_role": role.name},
        )
        return self._issue_tokens_for_user(user, ip_address=ip_address, user_agent=user_agent)

    def login(
        self,
        payload: LoginRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        normalized_email = payload.email.strip().lower()
        user = self.user_repo.get_by_email(normalized_email)
        if not user or not verify_password(payload.password, user.password_hash):
            self.audit.log_event(
                action="LOGIN_FAILED",
                actor_id=user.id if user else None,
                actor_email=normalized_email,
                outcome="FAILURE",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "invalid_credentials"},
            )
            self.security_alerts.record_failed_login(
                email=normalized_email,
                user_id=user.id if user else None,
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid email or password.")

        if not user.is_active:
            self.audit.log_event(
                action="LOGIN_FAILED",
                actor_id=user.id,
                actor_email=user.email,
                outcome="FAILURE",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "account_inactive"},
            )
            self.security_alerts.record_failed_login(
                email=user.email,
                user_id=user.id,
                ip_address=ip_address,
            )
            raise AuthorizationError("This account has been deactivated by an administrator.")

        if user.mfa_enabled and user.mfa_secret:
            mfa_token = secrets.token_urlsafe(32)
            token_hash = hash_token(mfa_token)
            redis_store.set_ex(f"auth:mfa:{token_hash}", 300, user.id)
            self.audit.log_event(
                action="MFA_CHALLENGE_ISSUED",
                actor_id=user.id,
                actor_email=user.email,
                resource_type="user",
                resource_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            return TokenResponse(
                mfa_required=True,
                mfa_token=mfa_token,
                expires_in=300,
            )

        self.audit.log_event(
            action="USER_LOGIN",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return self._issue_tokens_for_user(user, ip_address=ip_address, user_agent=user_agent)

    def _verify_mfa_or_recovery(self, user: User, code: str) -> bool:
        if user.mfa_secret and verify_totp_code(user.mfa_secret, code):
            return True
        if user.mfa_recovery_hashes:
            try:
                hashes: list[str] = json.loads(user.mfa_recovery_hashes)
            except ValueError:
                hashes = []
            normalized = code.strip().upper()
            for idx, hashed in enumerate(hashes):
                if verify_password(normalized, hashed):
                    hashes.pop(idx)
                    user.mfa_recovery_hashes = json.dumps(hashes)
                    self.db.commit()
                    return True
        return False

    def verify_mfa_login(
        self,
        mfa_token: str,
        code: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        token_hash = hash_token(mfa_token)
        key = f"auth:mfa:{token_hash}"
        user_id = redis_store.get(key)
        if not user_id:
            raise AuthenticationError("MFA verification session has expired. Please sign in again.")
        user = self.user_repo.get_by_id(user_id)
        if not user or not user.is_active:
            raise AuthenticationError("Account is unavailable.")
        if not self._verify_mfa_or_recovery(user, code):
            self.audit.log_event(
                action="MFA_VERIFY_FAILED",
                actor_id=user.id,
                actor_email=user.email,
                outcome="FAILURE",
                ip_address=ip_address,
                user_agent=user_agent,
            )
            self.security_alerts.record_failed_login(
                email=user.email,
                user_id=user.id,
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid authenticator or recovery code.")

        redis_store.delete(key)
        self.audit.log_event(
            action="USER_LOGIN",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"mfa_verified": True},
        )
        return self._issue_tokens_for_user(user, ip_address=ip_address, user_agent=user_agent)

    def setup_mfa(self, user: User) -> tuple[str, str, list[str]]:
        settings = get_settings()
        secret = generate_totp_secret()
        recovery_codes = generate_recovery_codes(8)
        recovery_hashes = [hash_password(code) for code in recovery_codes]
        user.mfa_secret = secret
        user.mfa_recovery_hashes = json.dumps(recovery_hashes)
        user.mfa_enabled = False
        self.db.commit()
        uri = build_otpauth_uri(secret, user.email, issuer=settings.MFA_ISSUER_NAME)
        return secret, uri, recovery_codes

    def enable_mfa(
        self,
        user: User,
        code: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if not user.mfa_secret:
            raise ValidationError("Start MFA setup first to generate a secret.")
        if not verify_totp_code(user.mfa_secret, code):
            raise AuthenticationError("Invalid 6-digit authenticator code.")
        user.mfa_enabled = True
        self.db.commit()
        self.audit.log_event(
            action="MFA_ENABLED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.notifications.create_notification(
            user_id=user.id,
            category="SECURITY",
            title="Two-factor authentication enabled",
            message="TOTP multi-factor authentication is now active on your TrustShare account.",
            resource_type="user",
            resource_id=user.id,
            recipient_email=user.email,
            send_email=True,
        )

    def disable_mfa(
        self,
        user: User,
        password: str,
        code: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if not verify_password(password, user.password_hash):
            raise AuthenticationError("Password is incorrect.")
        if user.mfa_enabled and not self._verify_mfa_or_recovery(user, code):
            raise AuthenticationError("Invalid authenticator or recovery code.")
        user.mfa_enabled = False
        user.mfa_secret = None
        user.mfa_recovery_hashes = None
        self.db.commit()
        self.audit.log_event(
            action="MFA_DISABLED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    def request_password_reset(
        self,
        email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> str | None:
        """Create a single-use Redis reset token (returned ONLY in dev/test logs when SMTP is off)."""
        settings = get_settings()
        normalized_email = email.strip().lower()
        user = self.user_repo.get_by_email(normalized_email)
        if not user or not user.is_active:
            return None

        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_token(raw_token)
        ttl_seconds = max(5, settings.PASSWORD_RESET_EXPIRE_MINUTES) * 60
        redis_store.set_ex(f"auth:pwd_reset:{token_hash}", ttl_seconds, user.id)

        reset_link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw_token}"
        self.notifications.dispatch_email_async(
            to_email=user.email,
            subject="[TrustShare] Reset your password",
            body=(
                f"Hello {user.full_name},\n\n"
                f"Use the link below within {settings.PASSWORD_RESET_EXPIRE_MINUTES} minutes to reset your password:\n"
                f"{reset_link}\n\n"
                "If you did not request this, you can safely ignore this email."
            ),
        )
        self.audit.log_event(
            action="PASSWORD_RESET_REQUESTED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        if settings.ENVIRONMENT == "development" and not settings.SMTP_ENABLED:
            logger.info("DEV password reset link for %s: %s", user.email, reset_link)
            return reset_link
        return None

    def reset_password(
        self,
        token: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        token_hash = hash_token(token.strip())
        key = f"auth:pwd_reset:{token_hash}"
        user_id = redis_store.get(key)
        if not user_id:
            raise AuthenticationError("Password reset link is invalid or has expired.")
        user = self.user_repo.get_by_id(user_id)
        if not user or not user.is_active:
            raise AuthenticationError("Account is unavailable.")

        validate_password_strength(new_password)
        user.password_hash = hash_password(new_password)
        self.db.commit()
        redis_store.delete(key)

        self.audit.log_event(
            action="PASSWORD_RESET_COMPLETED",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.notifications.create_notification(
            user_id=user.id,
            category="SECURITY",
            title="Password reset completed",
            message="Your TrustShare password was reset using a recovery link.",
            resource_type="user",
            resource_id=user.id,
            recipient_email=user.email,
            send_email=True,
        )

    def oauth_login_or_register(
        self,
        provider: str,
        subject: str,
        email: str,
        full_name: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        normalized_email = email.strip().lower()
        user = self.user_repo.get_by_email(normalized_email)
        if user:
            if not user.is_active:
                raise AuthorizationError("This account has been deactivated by an administrator.")
            if not user.oauth_provider:
                user.oauth_provider = provider
                user.oauth_subject = subject
                self.db.commit()
        else:
            roles = seed_roles(self.db)
            is_first_user = self.user_repo.count_users() == 0
            default_role_name = RoleName.SUPER_ADMIN.value if is_first_user else RoleName.EMPLOYEE.value
            role = roles[default_role_name]
            user = User(
                full_name=(full_name or normalized_email.split("@")[0]).strip()[:150],
                email=normalized_email,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                role_id=role.id,
                is_active=True,
                is_verified=True,
                oauth_provider=provider,
                oauth_subject=subject,
            )
            self.user_repo.create(user)
            self.db.commit()
            user = self.user_repo.get_by_id(user.id) or user
            self.audit.log_event(
                action="USER_REGISTERED",
                actor_id=user.id,
                actor_email=user.email,
                resource_type="user",
                resource_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"assigned_role": role.name, "oauth_provider": provider},
            )

        self.audit.log_event(
            action="USER_LOGIN",
            actor_id=user.id,
            actor_email=user.email,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"oauth_provider": provider},
        )
        return self._issue_tokens_for_user(user, ip_address=ip_address, user_agent=user_agent)

    def refresh(
        self,
        refresh_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        if not refresh_token:
            raise AuthenticationError("Refresh token is required.")
        payload = decode_token(refresh_token, expected_type="refresh")
        jti = payload["jti"]
        user_id = payload["sub"]

        stored_user_id = redis_store.consume_refresh_jti(jti)
        if stored_user_id is None or stored_user_id != user_id:
            raise AuthenticationError("Refresh token has been revoked or already used.")

        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise AuthenticationError("Account no longer exists.")
        if not user.is_active:
            raise AuthorizationError("This account has been deactivated.")

        return self._issue_tokens_for_user(user, ip_address=ip_address, user_agent=user_agent)

    def logout(
        self,
        access_token: str | None,
        refresh_token: str | None,
        actor: User,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if access_token:
            try:
                payload = decode_token(access_token, expected_type="access")
                exp = int(payload.get("exp", 0))
                ttl = max(exp - int(datetime.now(timezone.utc).timestamp()), 1)
                redis_store.blacklist_access_jti(payload["jti"], ttl)
            except AuthenticationError:
                pass

        if refresh_token:
            try:
                r_payload = decode_token(refresh_token, expected_type="refresh")
                redis_store.revoke_refresh_jti(r_payload["jti"])
            except AuthenticationError:
                pass

        self.audit.log_event(
            action="SESSION_TERMINATED",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="user",
            resource_id=actor.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.audit.log_event(
            action="USER_LOGOUT",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="user",
            resource_id=actor.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    def change_password(
        self,
        actor: User,
        current_password: str,
        new_password: str,
        access_token: str | None = None,
        refresh_token: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if not verify_password(current_password, actor.password_hash):
            self.audit.log_event(
                action="PASSWORD_CHANGE_FAILED",
                actor_id=actor.id,
                actor_email=actor.email,
                resource_type="user",
                resource_id=actor.id,
                outcome="FAILURE",
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "incorrect_current_password"},
            )
            raise AuthenticationError("Current password is incorrect.")

        validate_password_strength(new_password)
        if verify_password(new_password, actor.password_hash):
            raise ConflictError("New password must be different from your current password.")

        actor.password_hash = hash_password(new_password)
        self.db.commit()

        # Revoke the active tokens so callers must re-authenticate with the new password
        if access_token:
            try:
                payload = decode_token(access_token, expected_type="access")
                exp = int(payload.get("exp", 0))
                ttl = max(exp - int(datetime.now(timezone.utc).timestamp()), 1)
                redis_store.blacklist_access_jti(payload["jti"], ttl)
            except AuthenticationError:
                pass
        if refresh_token:
            try:
                r_payload = decode_token(refresh_token, expected_type="refresh")
                redis_store.revoke_refresh_jti(r_payload["jti"])
            except AuthenticationError:
                pass

        self.audit.log_event(
            action="PASSWORD_CHANGED",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="user",
            resource_id=actor.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.notifications.create_notification(
            user_id=actor.id,
            category="SECURITY",
            title="Your password was changed",
            message="Your TrustShare account password was updated. Please sign in again with your new password.",
            resource_type="user",
            resource_id=actor.id,
            recipient_email=actor.email,
            send_email=True,
        )
