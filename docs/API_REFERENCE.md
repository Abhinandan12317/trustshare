# TrustShare — REST API v1 Reference

Base URL: `/api/v1` (except `/health` and `/api/health`). Protected routes accept `Authorization: Bearer <access_token>`.

## Health
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health`, `/api/health` | Public | Service & database connectivity status |

## Authentication (`/auth`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/auth/register` | Public | Register account & issue JWT + refresh cookie |
| POST | `/auth/login` | Public | Login (returns `mfa_required` + `mfa_token` if MFA enabled) |
| POST | `/auth/token` | Public | OAuth2 password-form token endpoint |
| POST | `/auth/refresh` | Cookie/Body | Rotate refresh token |
| POST | `/auth/logout` | Auth | Revoke access & refresh tokens |
| POST | `/auth/mfa/setup` | Auth | Generate TOTP secret, `otpauth://` URI & recovery codes |
| POST | `/auth/mfa/enable` | Auth | Verify 6-digit code and activate MFA |
| POST | `/auth/mfa/disable` | Auth | Disable MFA with password + TOTP/recovery code |
| POST | `/auth/mfa/verify` | Public | Complete MFA login challenge |
| POST | `/auth/forgot-password` | Public | Issue single-use reset token (sent via SMTP if enabled) |
| POST | `/auth/reset-password` | Public | Consume reset token & set new password |
| GET | `/auth/oauth/providers` | Public | Show enabled SSO providers (`google`, `github`) |
| GET | `/auth/oauth/{provider}/login` | Public | Redirect to Google or GitHub OAuth2 consent |
| GET | `/auth/oauth/{provider}/callback` | Public | Validate state, exchange code, issue JWT + refresh cookie |

## Users & RBAC (`/users`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/users/me` | Auth | Current user profile |
| PATCH | `/users/me` | Auth | Update display name |
| PATCH | `/users/me/password` | Auth | Change password & revoke active tokens |
| GET | `/users/collaborators` | Auth | Search users for sharing |
| GET | `/users/roles` | Admin | List seeded RBAC roles |
| GET | `/users/` | Admin | Paginated user directory |
| PATCH | `/users/{user_id}/role` | Admin | Update user role |
| PATCH | `/users/{user_id}/status` | Admin | Activate or suspend account |

## Organizations & Teams (`/organizations`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/organizations/` | Auth | Create organization profile |
| GET | `/organizations/` | Auth | List user's organizations (or all for platform admin) |
| GET | `/organizations/{org_id}` | Org Member | Organization details |
| PATCH | `/organizations/{org_id}` | Org Admin | Update org name/description |
| GET / POST / DELETE | `/organizations/{org_id}/members` (`/{user_id}`) | Org Member / Admin | List, add, or remove org members |
| GET / POST / PATCH / DELETE | `/organizations/{org_id}/teams` (`/{team_id}`) | Org Member / Admin | Manage teams inside org |
| GET / POST / DELETE | `/organizations/{org_id}/teams/{team_id}/members` (`/{user_id}`) | Org Member / Admin | Manage team members |
| GET / POST / DELETE | `/organizations/{org_id}/teams/{team_id}/files` (`/{share_id}`) | Org Member / Owner | Share/list/revoke files with a team |
| GET | `/organizations/{org_id}/activity` | Org Member | Organization activity report |
| GET | `/organizations/{org_id}/teams/{team_id}/activity` | Org Member | Team activity report |

## Folders (`/folders`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/folders/` | Auth | Create folder |
| GET | `/folders/` | Auth | List owned and shared folders |
| PATCH | `/folders/{folder_id}` | Owner | Rename or move folder (cycle-protected) |
| DELETE | `/folders/{folder_id}` | Owner | Delete empty folder |
| POST / GET / DELETE | `/folders/{folder_id}/shares` (`/{share_id}`) | Owner | Share folder with user/team, list, or revoke |

## Files, Metadata & Versioning (`/files`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/files/dashboard` | Auth | Dashboard metrics & recent activity |
| POST | `/files/upload` | Auth | Validate, encrypt (AES-256-GCM), and store file |
| GET | `/files/` | Auth | Search, filter, and paginate files |
| GET | `/files/{file_id}` | Authorized | File metadata, encryption summary, versions, permissions |
| PATCH | `/files/{file_id}` | Owner | Rename, edit description/tags, or move folder |
| GET | `/files/{file_id}/preview` | `VIEWER`+ | Inline decrypted preview (`Cache-Control: no-store`) |
| GET | `/files/{file_id}/download` | `DOWNLOADER`+ | Decrypted attachment download (`403` for `VIEWER`) |
| DELETE | `/files/{file_id}` | Owner | Soft-delete file, revoke shares, delete ciphertext |
| PUT | `/files/{file_id}/permissions/{user_id}` | Owner | Update collaborator permission |
| GET / POST | `/files/{file_id}/versions` | Authorized / `EDITOR`+ | List versions or upload new encrypted version |
| GET | `/files/{file_id}/versions/{n}/download` | `DOWNLOADER`+ | Download historical version |
| POST | `/files/{file_id}/versions/{n}/restore` | Owner | Restore previous version as current |

## Secure Sharing (`/shares`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/shares/` | Owner | Create direct user share or temporary hashed share link |
| GET | `/shares/?scope=all\|by_me\|with_me` | Auth | List shares |
| POST | `/shares/access/validate` | Public | Validate share link metadata |
| GET | `/shares/access/{token}/preview` | Public | Inline preview for valid link |
| GET | `/shares/access/{token}/download` | Public | Download for `DOWNLOADER` link (atomic counter) |
| GET / PATCH / DELETE | `/shares/{share_id}` | Owner | View, update, or revoke share |

## Audit Logs (`/audit-logs`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/audit-logs/` | Auth (scoped) / Admin | Filtered, paginated append-only audit query |
| GET | `/audit-logs/user/{user_id}` | Self / Admin | User activity history |
| GET | `/audit-logs/file/{file_id}` | Owner / Admin | File access history |
| GET | `/audit-logs/{event_id}` | Self / Admin | Single event lookup |

## Notifications (`/notifications`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/notifications/` | Auth | Paginated notifications |
| GET | `/notifications/unread-count` | Auth | Unread badge count |
| PATCH | `/notifications/read-all` | Auth | Mark all read |
| PATCH | `/notifications/{id}/read` | Auth | Mark single read |
| POST | `/notifications/run-expiration-reminders` | Admin | Manually trigger share expiration reminders |

## Security & Key Rotation (`/security`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/security/alerts` | Admin | Paginated security alerts |
| GET | `/security/alerts/{id}` | Admin | Single alert |
| PATCH | `/security/alerts/{id}/status` | Admin | Update status (`OPEN`/`ACKNOWLEDGED`/`RESOLVED`/`DISMISSED`) |
| POST | `/security/alerts/{id}/acknowledge` | Admin | Acknowledge alert |
| GET | `/security/key-status` | Admin | Active KEK version & pending rotation count |
| POST | `/security/rotate-keys?dry_run=false` | Admin | Re-wrap DEKs onto active master key version |

## Analytics (`/analytics`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/analytics/user` | Auth | User totals, active shares, unread notifications |
| GET | `/analytics/files?days=14` | Auth / Admin | Upload/preview/download/share time series |
| GET | `/analytics/security?days=14` | Admin | Failed logins, unauthorized access, alert severities |
| GET | `/analytics/admin` | Admin | Platform totals & infrastructure health modes |
| GET | `/analytics/storage` | Auth / Admin | Storage consumption & top consumers |
