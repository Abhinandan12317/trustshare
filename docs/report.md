# TrustShare — Final Internship Project Report

**Project Title:** TrustShare: Secure File-Sharing and Digital Collaboration Management Platform  
**Coverage:** Milestones 1–4 (Weeks 1–8)  
**Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, PostgreSQL, MongoDB, Redis, `cryptography`, `boto3`  
**Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Axios, Recharts  
**Deployment Targets:** Docker & Docker Compose (local/full-stack) · Vercel (frontend) + Render (backend) + AWS S3  

---

## 1. Objective

TrustShare is a secure file-sharing and digital collaboration platform built to protect sensitive documents through **server-side AES-256-GCM envelope encryption**, **role-based and resource-level access control**, **temporary expiring share links**, **append-only audit logging**, **rule-based security alerting**, **notifications**, and **analytics dashboards**.

It supports four operational personas:
- **Individual Users** uploading, encrypting, organizing, versioning, sharing, and tracking files
- **Organizations & Teams** managing organization profiles, members, teams, shared folders, team file shares, and activity reports
- **External Users** accessing files strictly through authorized, time-limited share links with enforced `VIEWER` vs `DOWNLOADER` permissions
- **Administrators** governing users, roles, account status, key rotation, expiration reminders, security alerts, audit logs, and platform health — without bypassing owner confidentiality to decrypt private files

---

## 2. Architecture Overview

```mermaid
flowchart TB
    UI["React 19 + TypeScript SPA (Vite / Vercel / Nginx)"]
    API["FastAPI Backend (/api/v1) — Python 3.12"]
    PG["PostgreSQL (Users, Roles, Orgs, Teams, Files, Versions, Shares, Alerts, Notifications)"]
    MG["MongoDB (Append-Only Audit & Activity Events, TTL Indexed)"]
    RD["Redis (Refresh JTIs, Blacklist, Rate Limits, MFA/Reset/OAuth State, Alert Windows)"]
    S3["AWS S3 Private Bucket (or LocalEncryptedStorageProvider)"]
    KMS["Envelope Key Manager (Local 256-bit Master Key + Rotation or AWS KMS)"]

    UI -->|HTTPS / JWT + HttpOnly Refresh Cookie| API
    API --> PG
    API --> MG
    API --> RD
    API --> S3
    API --> KMS
```

### Key Architectural Guarantees
- **Server-Side Encryption Boundary:** Plaintext files never touch object storage. Only chunked `TSAEAD1` AES-256-GCM ciphertext is written to AWS S3 (or local encrypted vault in dev).
- **Per-File Envelope Keys:** Each file receives a unique 256-bit Data Encryption Key (DEK), wrapped with the active Key Encryption Key (KEK) version (`LocalMasterKeyProvider` with historical keyring or `AWSKMSKeyProvider`). Keys are never exposed to clients.
- **In-Memory / Spooled Decryption:** Files are decrypted into a bounded `SpooledTemporaryFile` (4 MiB memory threshold) and streamed with `Cache-Control: no-store, no-cache, must-revalidate, private`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **Admin Confidentiality:** Platform administrators manage users, roles, alerts, audits, and key rotation, but `PermissionService` does not grant automatic read/decrypt access to other users' private files.
- **Production Safety Guards:** `backend/app/core/config.py` blocks SQLite, weak `JWT_SECRET_KEY`, missing `ENCRYPTION_MASTER_KEY`, and `ALLOW_DEV_FALLBACKS=true` whenever `ENVIRONMENT` is `staging` or `production`.

---

## 3. Outcomes Achieved

| # | Required Outcome | Status |
| --- | --- | --- |
| (i) | Developed and prepared deployment for a secure file-sharing & document management platform | **Complete** |
| (ii) | Implemented authentication, MFA, password recovery, OAuth2 SSO, JWT/refresh rotation, and RBAC | **Complete** |
| (iii) | Built validated file upload, categorization, folder hierarchy, metadata editing, versioning, and encrypted storage | **Complete** |
| (iv) | Built direct sharing, team/folder sharing, hashed expiring share links, download limits, and revocation | **Complete** |
| (v) | Implemented activity monitoring and append-only MongoDB audit logs with secret redaction | **Complete** |
| (vi) | Built in-app + optional SMTP notifications, expiration reminders, and 6-rule security alert engine | **Complete** |
| (vii) | Developed user, file, security, storage, and admin analytics dashboards using Recharts | **Complete** |
| (viii) | Implemented AES-256-GCM chunked envelope encryption, AWS KMS option, and key rotation workflow | **Complete** |
| (ix) | Configured Dockerfiles, Docker Compose (5 services), Render Blueprint, and Vercel config | **Complete** |

---

## 4. Module-by-Module Summary

### 4.1 User Authentication Module (`/api/v1/auth`, `/api/v1/users`)
- Registration and login with **bcrypt** password hashing (cost factor 12) and strength validation
- **JWT** short-lived access tokens (held in memory in React — never `localStorage`) + `HttpOnly` **refresh token** rotation with Redis JTI revocation
- **Multi-Factor Authentication (TOTP MFA)**: RFC 6238 authenticator setup (`otpauth://` URI + secret), 8 bcrypt-hashed one-time recovery codes, login verification challenge, and password-protected disable
- **Password Recovery**: Single-use SHA-256-hashed Redis reset tokens (`/forgot-password`, `/reset-password`) with non-blocking SMTP delivery
- **OAuth2 Integration**: `OAuth2PasswordBearer` (`/auth/token`) plus **Google and GitHub OAuth2 SSO** (`/auth/oauth/{provider}/login` & `/callback`) with CSRF `state` verification in Redis
- **RBAC**: Five seeded roles (`Super Admin`, `Organization Admin`, `Manager`, `Employee`, `Guest`)

### 4.2 File Management Module (`/api/v1/files`, `/api/v1/folders`)
- Validated uploads (extension allowlist, MIME check, magic-byte inspection, max size limit, per-user quota check)
- Automatic categorization (`Document`, `Spreadsheet`, `Presentation`, `Image`, `Archive`, `Code`, `Text`, `Other`)
- Folder management: create, list, **rename/move with cycle protection**, delete, and **folder sharing** (`user` or `team` with optional expiry)
- File search, category/folder filtering, pagination
- **File Metadata Management**: `PATCH /api/v1/files/{file_id}` (rename, description, comma-separated tags, move folder)
- **File Version Management**: Upload new encrypted versions (`POST /files/{id}/versions`), list history, download any historical version, and restore previous versions (`POST /files/{id}/versions/{n}/restore`)

### 4.3 Secure Sharing Module (`/api/v1/shares`)
- Direct user-to-user shares and **temporary shareable links** stored as SHA-256 hashes (raw token returned once on creation)
- Strict separation between **`VIEWER`** (inline preview only; HTTP `403` on download) and **`DOWNLOADER`** (preview + download)
- Expiration timestamps (`expires_at`), atomic download counters (`max_downloads`), and immediate revocation
- Public rate-limited external-user portal (`/share/:token`)

### 4.4 Organizations & Teams Module (`/api/v1/organizations`)
- Organization profiles (create, list, inspect, update) with `OWNER` / `ADMIN` / `MEMBER` memberships
- Team management inside organizations (`LEAD` / `MEMBER` roles)
- Team file sharing (`TeamFileShare`) and folder sharing (`FolderShare`), automatically inherited in `PermissionService`
- Organization-wide and team-scoped **activity reports** pulled from the audit log store

### 4.5 Encryption & Security Module
- Chunked **`TSAEAD1`** authenticated encryption using **AES-256-GCM** (1 MiB chunks, per-chunk nonce derivation + SHA-256 plaintext verification)
- Unique 256-bit DEK per file wrapped under `LocalMasterKeyProvider` or `AWSKMSKeyProvider`
- **Key Rotation**: `PREVIOUS_ENCRYPTION_MASTER_KEYS` keyring for zero-downtime decryption of older versions + admin `GET /api/v1/security/key-status` & `POST /api/v1/security/rotate-keys` (supports `dry_run=true`)
- Storage abstraction: `S3StorageProvider` (private AWS S3 with AES-256 SSE and optional ACL for *Bucket owner enforced* buckets) and `LocalEncryptedStorageProvider` (path-traversal confined vault)

### 4.6 Access Monitoring, Alerts & Notifications (`/api/v1/audit-logs`, `/api/v1/security`, `/api/v1/notifications`)
- Append-only **MongoDB** audit log store with TTL retention (`MONGODB_AUDIT_RETENTION_DAYS`), structured indexes, pagination, and recursive **secret redaction** (`password`, `token`, `secret`, `key`, `authorization`, etc.)
- **6 Rule-Based Suspicious Activity Detectors** (Redis-windowed counters):
  1. `REPEATED_FAILED_LOGIN` (default threshold: 3 / 300s)
  2. `REPEATED_UNAUTHORIZED_ACCESS` (default: 2 / 300s)
  3. `EXPIRED_SHARE_ACCESS_ATTEMPT` (default: 2 / 300s)
  4. `REVOKED_ACCESS_ATTEMPT` (default: 1 / 300s)
  5. `UNUSUAL_DOWNLOAD_VOLUME` (default: 10 / 300s)
  6. `ABNORMAL_SHARING_VOLUME` (default: 10 / 300s)
- Persistent in-app notifications + optional non-blocking SMTP emails for sharing, permission changes, non-owner/link downloads, password/MFA changes, role/status updates, security alerts, and **automated share expiration reminders** (background scheduler in `main.py` + manual admin trigger)

### 4.7 Analytics Dashboard Module (`/api/v1/analytics`)
- **User & File Analytics**: storage used vs quota, upload/preview/download/share time-series charts (`days=1..90`)
- **Security Dashboard**: failed logins, unauthorized attempts, alert severity breakdowns
- **Admin Dashboard**: total users, role distribution, storage utilization, top consumers, sharing reports, live DB/Redis/Mongo/SMTP health status, key rotation & expiry reminder controls

---

## 5. Database Evolution (Alembic Migrations)

| Revision | Parent | Purpose |
| --- | --- | --- |
| `0001_milestone1_core` | — | Roles, users, folders, files, file_permissions, shares |
| `0002_milestone2_crypto` | `0001` | `encryption_metadata`, `file_versions` |
| `0003_milestone3_monitoring` | `0002` | `notifications`, `security_alerts` |
| `0003_reconcile_versioning` | `0002` | Versioning column reconciliation & v1 backfill |
| `0004_merge_heads` | both `0003` | Merges parallel heads into a single linear head |
| `0005_complete_features` | `0004` | MFA & OAuth2 columns on `users`, `description`/`tags` on `files`, `reminder_sent_at` on `shares`, plus `organizations`, `organization_members`, `teams`, `team_members`, `team_file_shares`, `folder_shares` |

---

## 6. Performance & Security Design Notes

- **Bounded Memory Crypto:** Chunked 1 MiB encryption/decryption and 4 MiB `SpooledTemporaryFile` keep memory usage predictable even for 100 MiB uploads.
- **Database Indexing:** Composite indexes on `files(owner_id, status)`, `files(folder_id, status)`, `shares(file_id, is_revoked)`, `shares(recipient_id, is_revoked)`, `team_file_shares(file_id)`, `folder_shares`, and MongoDB compound indexes on `(actor_id, timestamp)` and `(resource_id, timestamp)`.
- **Atomic Download Limits:** Conditional SQL update in `ShareRepository.atomic_increment_download` prevents concurrent requests from exceeding `max_downloads`.
- **Rate Limiting:** Redis-backed per-endpoint rate limiters protect auth, MFA verify, forgot/reset password, and public share endpoints.
- **Frontend Security:** Access token held strictly in JavaScript memory (no `localStorage`/`sessionStorage`), cross-site `HttpOnly; Secure; SameSite=None` refresh cookie in production, and Nginx/Vercel security headers (`nosniff`, `SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, CSP).

---

## 7. Honest Limitations & Verification Notes

- **Browser Screen Capture:** Inline preview hides download controls for `VIEWER` grants and suppresses the PDF toolbar (`#toolbar=0&navpanes=0`), deterring casual saving, though standard web apps without OS-level DRM cannot prevent screenshots or external cameras.
- **Antivirus Scanning:** File uploads validate extension, MIME type, magic bytes, size, and quota, not malware scanning.
- **Cloud Storage:** AWS S3 (and S3-compatible providers like Cloudflare R2 / MinIO via `AWS_S3_ENDPOINT_URL`) is implemented; Azure Blob Storage is not implemented (the specification permits *AWS S3 or Azure Blob Storage*).
- **Automated Test Execution:** The 28 existing automated tests cover M1–M4 core flows (see [TEST_REPORT.md](./TEST_REPORT.md)). The newly added M4+ features (MFA, password reset, OAuth2 SSO, Organizations/Teams, folder sharing, version upload/restore, key rotation, expiration reminders) pass TypeScript type-checking and Vite production build; run `alembic upgrade head`, `pytest`, and `docker compose up --build` locally to finalize runtime verification before final submission.

---

## 8. Documentation Index

- [MILESTONE_VERIFICATION.md](./MILESTONE_VERIFICATION.md) — Requirement-by-requirement verification matrix
- [TEST_REPORT.md](./TEST_REPORT.md) — Structured test cases, expected/actual results, and pass/fail status
- [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md) — Docker Compose + Vercel & Render deployment guide
- [API_REFERENCE.md](./API_REFERENCE.md) — Complete REST API v1 reference (all 89 endpoints + health)
