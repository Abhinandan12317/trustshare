import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import get_current_user, oauth2_scheme, rate_limit
from app.core.exceptions import AuthenticationError, AuthorizationError, ValidationError
from app.database.postgres import get_db
from app.database.redis import redis_store
from app.models.user import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MFADisableRequest,
    MFALoginVerifyRequest,
    MFASetupResponse,
    MFAVerifyRequest,
    OAuthProvidersResponse,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
)
from app.schemas.common import MessageResponse
from app.services.auth_service import AuthService
from app.utils.file_validation import extract_client_meta

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "trustshare_refresh_token"


def _set_refresh_cookie(request: Request, response: Response, refresh_token: str) -> None:
    settings = get_settings()
    is_https = (
        request.headers.get("x-forwarded-proto") == "https"
        or request.url.scheme == "https"
        or settings.ENVIRONMENT in {"staging", "production"}
    )
    max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=max_age,
        httponly=True,
        secure=is_https,
        samesite="none" if is_https else "lax",
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(request: Request, response: Response) -> None:
    settings = get_settings()
    is_https = (
        request.headers.get("x-forwarded-proto") == "https"
        or request.url.scheme == "https"
        or settings.ENVIRONMENT in {"staging", "production"}
    )
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        secure=is_https,
        samesite="none" if is_https else "lax",
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", limit=20, window_seconds=60))],
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ip, ua = extract_client_meta(request)
    service = AuthService(db)
    result = service.register(payload, ip_address=ip, user_agent=ua)
    _set_refresh_cookie(request, response, result.refresh_token)
    return result


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth_login", limit=30, window_seconds=60))],
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ip, ua = extract_client_meta(request)
    service = AuthService(db)
    result = service.login(payload, ip_address=ip, user_agent=ua)
    if not result.mfa_required and result.refresh_token:
        _set_refresh_cookie(request, response, result.refresh_token)
    return result


@router.post("/token", response_model=TokenResponse)
def oauth2_token(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """OAuth2PasswordBearer-compatible token endpoint."""
    ip, ua = extract_client_meta(request)
    service = AuthService(db)
    result = service.login(
        LoginRequest(email=form_data.username, password=form_data.password),
        ip_address=ip,
        user_agent=ua,
    )
    if not result.mfa_required and result.refresh_token:
        _set_refresh_cookie(request, response, result.refresh_token)
    return result


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> TokenResponse:
    token = payload.refresh_token if payload and payload.refresh_token else request.cookies.get(REFRESH_COOKIE_NAME)
    if not token:
        raise AuthenticationError("Refresh token not provided.")
    ip, ua = extract_client_meta(request)
    service = AuthService(db)
    result = service.refresh(token, ip_address=ip, user_agent=ua)
    _set_refresh_cookie(request, response, result.refresh_token)
    return result


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = None,
    access_token: str | None = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    refresh_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    ip, ua = extract_client_meta(request)
    service = AuthService(db)
    service.logout(
        access_token=access_token,
        refresh_token=refresh_token,
        actor=current_user,
        ip_address=ip,
        user_agent=ua,
    )
    _clear_refresh_cookie(request, response)
    return MessageResponse(message="Logged out successfully.")


# --- Multi-Factor Authentication (TOTP) ---


@router.post("/mfa/setup", response_model=MFASetupResponse)
def mfa_setup(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MFASetupResponse:
    secret, uri, recovery_codes = AuthService(db).setup_mfa(current_user)
    return MFASetupResponse(secret=secret, otpauth_uri=uri, recovery_codes=recovery_codes)


@router.post("/mfa/enable", response_model=MessageResponse)
def mfa_enable(
    payload: MFAVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    ip, ua = extract_client_meta(request)
    AuthService(db).enable_mfa(current_user, payload.code, ip_address=ip, user_agent=ua)
    return MessageResponse(message="Two-factor authentication enabled successfully.")


@router.post("/mfa/disable", response_model=MessageResponse)
def mfa_disable(
    payload: MFADisableRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    ip, ua = extract_client_meta(request)
    AuthService(db).disable_mfa(
        current_user, payload.password, payload.code, ip_address=ip, user_agent=ua
    )
    return MessageResponse(message="Two-factor authentication disabled.")


@router.post(
    "/mfa/verify",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth_mfa_verify", limit=20, window_seconds=60))],
)
def mfa_verify_login(
    payload: MFALoginVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ip, ua = extract_client_meta(request)
    result = AuthService(db).verify_mfa_login(
        payload.mfa_token, payload.code, ip_address=ip, user_agent=ua
    )
    _set_refresh_cookie(request, response, result.refresh_token)
    return result


# --- Password Recovery ---


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_forgot_password", limit=10, window_seconds=60))],
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    ip, ua = extract_client_meta(request)
    AuthService(db).request_password_reset(payload.email, ip_address=ip, user_agent=ua)
    return MessageResponse(
        message="If an active account matches that email, a password reset link has been sent."
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_reset_password", limit=10, window_seconds=60))],
)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    ip, ua = extract_client_meta(request)
    AuthService(db).reset_password(payload.token, payload.new_password, ip_address=ip, user_agent=ua)
    return MessageResponse(message="Password has been reset successfully. You can now sign in.")


# --- OAuth2 SSO (Google & GitHub) ---


def _oauth_redirect_uri(provider: str, request: Request) -> str:
    settings = get_settings()
    if provider == "google" and settings.GOOGLE_OAUTH_REDIRECT_URI:
        return settings.GOOGLE_OAUTH_REDIRECT_URI
    if provider == "github" and settings.GITHUB_OAUTH_REDIRECT_URI:
        return settings.GITHUB_OAUTH_REDIRECT_URI
    base = settings.BACKEND_PUBLIC_URL.rstrip("/") if settings.BACKEND_PUBLIC_URL else str(request.base_url).rstrip("/")
    return f"{base}{settings.API_V1_PREFIX}/auth/oauth/{provider}/callback"


@router.get("/oauth/providers", response_model=OAuthProvidersResponse)
def list_oauth_providers() -> OAuthProvidersResponse:
    settings = get_settings()
    return OAuthProvidersResponse(
        google=bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET),
        github=bool(settings.GITHUB_OAUTH_CLIENT_ID and settings.GITHUB_OAUTH_CLIENT_SECRET),
    )


@router.get("/oauth/{provider}/login")
def oauth_login(provider: str, request: Request) -> RedirectResponse:
    settings = get_settings()
    provider = provider.lower()
    state = secrets.token_urlsafe(32)
    redirect_uri = _oauth_redirect_uri(provider, request)

    if provider == "google":
        if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.GOOGLE_OAUTH_CLIENT_SECRET:
            raise ValidationError("Google OAuth2 is not configured on this server.")
        redis_store.set_ex(f"auth:oauth_state:{state}", 600, "google")
        params = urlencode(
            {
                "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "prompt": "select_account",
            }
        )
        return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)

    if provider == "github":
        if not settings.GITHUB_OAUTH_CLIENT_ID or not settings.GITHUB_OAUTH_CLIENT_SECRET:
            raise ValidationError("GitHub OAuth2 is not configured on this server.")
        redis_store.set_ex(f"auth:oauth_state:{state}", 600, "github")
        params = urlencode(
            {
                "client_id": settings.GITHUB_OAUTH_CLIENT_ID,
                "redirect_uri": redirect_uri,
                "scope": "read:user user:email",
                "state": state,
            }
        )
        return RedirectResponse(f"https://github.com/login/oauth/authorize?{params}", status_code=302)

    raise ValidationError(f"Unsupported OAuth2 provider: {provider}")


@router.get("/oauth/{provider}/callback")
def oauth_callback(
    provider: str,
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    settings = get_settings()
    provider = provider.lower()
    frontend_cb = f"{settings.FRONTEND_URL.rstrip('/')}/oauth/callback"

    if error or not code or not state:
        return RedirectResponse(f"{frontend_cb}#error={error or 'oauth_denied'}", status_code=302)

    state_key = f"auth:oauth_state:{state}"
    expected_provider = redis_store.get(state_key)
    redis_store.delete(state_key)
    if expected_provider != provider:
        return RedirectResponse(f"{frontend_cb}#error=invalid_state", status_code=302)

    redirect_uri = _oauth_redirect_uri(provider, request)
    try:
        with httpx.Client(timeout=15.0) as client:
            if provider == "google":
                token_resp = client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": code,
                        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                        "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
                token_resp.raise_for_status()
                provider_token = token_resp.json()["access_token"]
                profile_resp = client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {provider_token}"},
                )
                profile_resp.raise_for_status()
                profile = profile_resp.json()
                email = profile.get("email")
                subject = str(profile.get("sub", ""))
                full_name = profile.get("name") or ""
            elif provider == "github":
                token_resp = client.post(
                    "https://github.com/login/oauth/access_token",
                    data={
                        "code": code,
                        "client_id": settings.GITHUB_OAUTH_CLIENT_ID,
                        "client_secret": settings.GITHUB_OAUTH_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                    },
                    headers={"Accept": "application/json"},
                )
                token_resp.raise_for_status()
                provider_token = token_resp.json()["access_token"]
                headers = {"Authorization": f"Bearer {provider_token}", "Accept": "application/json"}
                user_resp = client.get("https://api.github.com/user", headers=headers)
                user_resp.raise_for_status()
                profile = user_resp.json()
                subject = str(profile.get("id", ""))
                full_name = profile.get("name") or profile.get("login") or ""
                email = profile.get("email")
                if not email:
                    emails_resp = client.get("https://api.github.com/user/emails", headers=headers)
                    emails_resp.raise_for_status()
                    emails = emails_resp.json()
                    primary = next(
                        (e["email"] for e in emails if e.get("primary") and e.get("verified")),
                        None,
                    )
                    email = primary or next((e["email"] for e in emails if e.get("verified")), None)
            else:
                return RedirectResponse(f"{frontend_cb}#error=unsupported_provider", status_code=302)
    except Exception:
        return RedirectResponse(f"{frontend_cb}#error=oauth_exchange_failed", status_code=302)

    if not email:
        return RedirectResponse(f"{frontend_cb}#error=email_unavailable", status_code=302)

    ip, ua = extract_client_meta(request)
    try:
        result = AuthService(db).oauth_login_or_register(
            provider=provider,
            subject=subject,
            email=email,
            full_name=full_name,
            ip_address=ip,
            user_agent=ua,
        )
    except AuthorizationError:
        return RedirectResponse(f"{frontend_cb}#error=account_inactive", status_code=302)

    redirect = RedirectResponse(f"{frontend_cb}#access_token={result.access_token}", status_code=302)
    _set_refresh_cookie(request, redirect, result.refresh_token)
    return redirect
