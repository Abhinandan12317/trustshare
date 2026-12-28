# TrustShare — Deployment Guide

TrustShare ships with pre-configured Dockerfiles that require **no edits** during either local Docker Compose verification or Vercel + Render cloud deployment.

---

## 1. Local Docker Compose Verification (5 Services)

Runs `postgres`, `mongodb`, `redis`, `backend` (FastAPI + Alembic), and `frontend` (Nginx serving built React SPA) on one internal network.

```powershell
# Start full stack
docker compose up --build -d

# Check container health
docker compose ps

# Verify all 3 databases show "connected"
curl.exe -fsS http://localhost:3000/health
```

- **App URL:** `http://localhost:3000`
- **API Proxy:** `http://localhost:3000/api/v1`
- **Stop stack:** `docker compose down` (add `-v` only if you want to wipe database volumes)

---

## 2. Cloud Deployment: Vercel (Frontend) + Render (Backend)

### External Free-Tier Services Needed
- **PostgreSQL** (`DATABASE_URL`): auto-provisioned by `render.yaml` (Render Postgres) or Neon
- **MongoDB** (`MONGODB_URL`): MongoDB Atlas M0 free tier (`mongodb+srv://...`)
- **Redis** (`REDIS_URL`): Upstash Redis free tier (`rediss://...`)
- **Object Storage** (`STORAGE_PROVIDER=s3`): Private AWS S3 bucket (or Cloudflare R2 via `AWS_S3_ENDPOINT_URL`)

> **Why MongoDB is external on Render:** Render web service disks are ephemeral (restarts wipe stored audit logs) and the free tier has 512 MB RAM, so running MongoDB inside the backend container risks data loss and OOM crashes.

### Step A — Deploy Backend on Render
1. Push your GitHub branch.
2. In Render: **New → Blueprint** → select the repo (reads `render.yaml`).
3. Fill in environment variables in Render Dashboard:

| Env Var | Value / Notes |
| --- | --- |
| `CORS_ORIGINS` | `https://<your-app>.vercel.app` (comma-separated if multiple) |
| `FRONTEND_URL` | `https://<your-app>.vercel.app` (used for reset-password & OAuth2 redirects) |
| `BACKEND_PUBLIC_URL` | `https://<your-render-service>.onrender.com` (used for OAuth2 callbacks) |
| `MONGODB_URL` | `mongodb+srv://...` from MongoDB Atlas |
| `REDIS_URL` | `rediss://...` from Upstash |
| `ENCRYPTION_MASTER_KEY` | Generate: `python -c "import os, base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` |
| `AWS_REGION` | e.g. `ap-south-1` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | IAM credentials with S3 bucket access |
| `AWS_S3_BUCKET_NAME` | Your private S3 bucket name (Block Public Access ON) |
| `AWS_S3_ACL` | Leave blank for buckets with ACLs disabled (*Bucket owner enforced*) |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | Optional — enables Google SSO |
| `GITHUB_OAUTH_CLIENT_ID` / `GITHUB_OAUTH_CLIENT_SECRET` | Optional — enables GitHub SSO |
| `PREVIOUS_ENCRYPTION_MASTER_KEYS` | Optional — `v1:<old_b64_key>,v2:<old_b64_key>` when rotating keys |
| `SMTP_ENABLED` / `SMTP_*` | Optional — leave `false` until configuring email relay |

### Step B — Deploy Frontend on Vercel
1. Import the GitHub repo into Vercel (`vercel.json` handles build, SPA rewrites, and security headers).
2. Set one environment variable:
   - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com/api/v1`
3. Deploy and verify `CORS_ORIGINS` and `FRONTEND_URL` on Render match your final Vercel domain.

### Step C — Configure OAuth2 Redirect URIs (When Enabling SSO)
- **Google Cloud Console:**  
  `https://<your-render-service>.onrender.com/api/v1/auth/oauth/google/callback`
- **GitHub OAuth App:**  
  `https://<your-render-service>.onrender.com/api/v1/auth/oauth/github/callback`

---

## 3. Local Development Mode (Without Docker)

Single command (auto-detects `venv\Scripts\python.exe`, runs migrations, starts FastAPI `:8000` + Vite `:3000` with `/api` proxy):

```powershell
cd E:\TrustShare
npm run dev
```

*(Uses `ALLOW_DEV_FALLBACKS=true` from `backend/.env` so SQLite + in-memory MongoDB/Redis work locally.)*
