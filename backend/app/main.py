import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import logger
from app.database.mongodb import mongo_store
from app.database.postgres import SessionLocal, check_postgres_health
from app.database.redis import redis_store
from app.database.seed import seed_roles
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services.notification_service import NotificationService


async def _expiration_reminder_loop(interval_minutes: int) -> None:
    await asyncio.sleep(30)
    while True:
        try:
            db = SessionLocal()
            try:
                count = NotificationService(db).send_expiration_reminders()
                if count > 0:
                    logger.info("Sent %d share expiration reminder(s).", count)
            finally:
                db.close()
        except Exception as exc:
            logger.warning("Expiration reminder check skipped: %s", exc)
        await asyncio.sleep(max(1, interval_minutes) * 60)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    logger.info("Starting %s v%s (%s)", settings.APP_NAME, settings.APP_VERSION, settings.ENVIRONMENT)

    # Seed RBAC roles idempotently if tables are migrated
    db = SessionLocal()
    try:
        seed_roles(db)
    except Exception as exc:
        logger.warning("Role seeding deferred (run alembic upgrade head if schema is uninitialized): %s", exc)
    finally:
        db.close()

    # Connect MongoDB and Redis
    try:
        mongo_store.connect()
    except Exception as exc:
        logger.warning("MongoDB startup connection warning: %s", exc)

    try:
        redis_store.connect()
    except Exception as exc:
        logger.warning("Redis startup connection warning: %s", exc)

    reminder_task = None
    if settings.EXPIRATION_REMINDER_INTERVAL_MINUTES > 0:
        reminder_task = asyncio.create_task(
            _expiration_reminder_loop(settings.EXPIRATION_REMINDER_INTERVAL_MINUTES)
        )

    yield

    if reminder_task is not None:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass

    mongo_store.close()
    redis_store.close()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Enterprise-grade encrypted file-sharing and collaboration platform.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        expose_headers=["Content-Disposition", "Content-Type", "Content-Length"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @app.get("/health", tags=["Health"])
    @app.get("/api/health", tags=["Health"])
    def health_check() -> dict:
        pg_ok = check_postgres_health()
        mongo_status = mongo_store.check_health()
        redis_status = redis_store.check_health()
        return {
            "status": "ok" if pg_ok else "degraded",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
            "storage_provider": settings.STORAGE_PROVIDER,
            "databases": {
                "relational": "connected" if pg_ok else "disconnected",
                "audit_mongodb": mongo_status,
                "cache_redis": redis_status,
            },
        }

    return app


app = create_app()
