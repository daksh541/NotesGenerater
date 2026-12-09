"""
NotebookLM-Lite Backend

FastAPI application with modular architecture supporting:
- Multi-format document processing (PDF, DOCX, TXT, MD, HTML)
- RAG-based Q&A with vector search
- Controllable podcast generation with structured output
"""
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .api.routes.chat import router as chat_router
from .api.routes.config import router as config_router
from .api.routes.documents import router as documents_router
from .api.routes.artifacts import router as artifacts_router
from .api.routes.podcast import router as podcast_router
from .api.routes.sources import router as sources_router
from .api.routes.notes import router as notes_router
from .api.routes.slide_decks import router as slide_decks_router
from .api.routes.stellegent_auth import router as stellegent_auth_router
from .api.routes.stellegent_subjects import router as stellegent_subjects_router
from .api.routes.stellegent_lectures import router as stellegent_lectures_router
from .api.routes.stellegent_study import router as stellegent_study_router
from .api.routes.lectra_api import router as lectra_router
from .api.routes.lectra_saas_api import router as lectra_saas_router

logger = logging.getLogger("lectra.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    settings = get_settings()
    
    # 确保目录存在
    os.makedirs(settings.upload_dir, exist_ok=True)
    os.makedirs(settings.output_dir, exist_ok=True)
    os.makedirs(settings.chroma_persist_dir, exist_ok=True)

    from .dependencies import DependencyContainer

    if settings.vector_store_type == "seekdb":
        repository = DependencyContainer.get_knowledge_repository(settings=settings)
        initialize_storage = getattr(repository, "initialize_storage", None)
        if callable(initialize_storage):
            await initialize_storage()

    try:
        yield
    finally:
        DependencyContainer.reset_runtime_caches()


# 创建应用
settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="NotebookLM-Lite - 多格式文档处理、RAG问答、播客生成",
    lifespan=lifespan
)

# CORS 配置 (Secure production CORS with Vercel regex & custom origins)
cors_origins_env = os.getenv("CORS_ORIGINS", "")
if cors_origins_env.strip():
    allowed_origins = [o.strip() for o in cors_origins_env.split(",") if o.strip()]
else:
    allowed_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
    ]

allow_creds = allowed_origins != ["*"]
cors_regex = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=allow_creds,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_origin_regex=cors_regex,
)

# Sliding-window rate limiter & security headers middleware
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_SENSITIVE_PATHS = (
    "/api/lectra/auth/login",
    "/api/lectra/auth/signup",
    "/api/lectra/auth/register",
    "/api/lectra/auth/forgot-password",
    "/api/lectra/auth/reset-password",
    "/api/lectra/public/contact",
)


@app.middleware("http")
async def lectra_security_and_rate_limit_middleware(request: Request, call_next):
    rate_limit_enabled = os.getenv("LECTRA_RATE_LIMIT_ENABLED", "true").lower() == "true"
    if rate_limit_enabled and request.url.path in _SENSITIVE_PATHS:
        max_req = int(os.getenv("LECTRA_AUTH_RATE_LIMIT_PER_MIN", "60"))
        client_ip = request.client.host if request.client else "unknown"
        bucket_key = f"{client_ip}:{request.url.path}"
        now = time.time()
        q = _rate_buckets[bucket_key]
        while q and now - q[0] > 60.0:
            q.popleft()
        if len(q) >= max_req:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait a minute before trying again."},
                headers={"Retry-After": "60"},
            )
        q.append(now)

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled server exception on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred. Please try again later."},
        )

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    if os.getenv("LECTRA_ENV", "").lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


# 注册路由
app.include_router(lectra_router, prefix="/api")
app.include_router(lectra_saas_router, prefix="/api")
app.include_router(stellegent_auth_router, prefix="/api")
app.include_router(stellegent_subjects_router, prefix="/api")
app.include_router(stellegent_lectures_router, prefix="/api")
app.include_router(stellegent_study_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(config_router, prefix="/api")
app.include_router(sources_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(artifacts_router, prefix="/api")
app.include_router(podcast_router, prefix="/api")
app.include_router(notes_router, prefix="/api")
app.include_router(slide_decks_router, prefix="/api")

# Static files for uploaded lecture images and previews
os.makedirs(settings.upload_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")


def _check_lectra_database_health() -> dict:
    """Checks the critical LECTRA relational database dependency (PostgreSQL or SQLite)."""
    from .api.routes.lectra_api import get_repo

    try:
        repo = get_repo()
        cls_name = type(repo).__name__
        if hasattr(repo, "_cursor") and callable(getattr(repo, "_cursor")):
            # PostgreSQL pooled repository
            if not getattr(repo, "_pool", None):
                return {
                    "status": "unhealthy",
                    "required": True,
                    "engine": "postgresql",
                    "error": "PostgreSQL connection pool is not initialized",
                }
            with repo._cursor(commit=False) as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            return {"status": "healthy", "required": True, "engine": "postgresql"}

        conn = getattr(repo, "_conn", None)
        if conn is None:
            return {
                "status": "unhealthy",
                "required": True,
                "engine": cls_name,
                "error": "Database connection is not initialized",
            }
        conn.execute("SELECT 1").fetchone()
        return {"status": "healthy", "required": True, "engine": "sqlite"}
    except Exception as exc:
        return {
            "status": "unhealthy",
            "required": True,
            "engine": os.getenv("LECTRA_DB_ENGINE", "sqlite"),
            "error": f"{type(exc).__name__}: {exc}",
        }


async def _build_readiness_report() -> tuple[int, dict]:
    """Evaluates critical vs optional dependencies for /health and /health/ready."""
    from .dependencies import get_vector_store
    from .infrastructure.supabase_client import storage_manager, supabase_config

    current_settings = get_settings()
    embedding_profile = current_settings.api.models.embedding_model
    embedding_configured = bool(embedding_profile.model and embedding_profile.api_key)

    # 1. Critical dependency: LECTRA relational database
    db_check = _check_lectra_database_health()

    # 2. Critical dependency: Local/cloud storage root availability
    try:
        storage_root = storage_manager.storage_root
        storage_ok = storage_root.exists() and storage_root.is_dir()
        storage_check = {
            "status": "healthy" if storage_ok else "unhealthy",
            "required": True,
            "cloud_configured": supabase_config.is_cloud_configured,
        }
    except Exception as exc:
        storage_check = {
            "status": "unhealthy",
            "required": True,
            "cloud_configured": False,
            "error": type(exc).__name__,
        }

    # 3. Optional dependency: Legacy NotebookLM-Lite SeekDB vector search
    vector_error: str | None = None
    try:
        vector_store = get_vector_store()
        stats = await vector_store.get_stats()
        storage = stats.get("storage", {})
        native_available = bool(storage.get("native_available", False))
        actual_vector_backend = storage.get("vector_backend", stats.get("backend", "unknown"))
    except Exception as exc:
        native_available = False
        actual_vector_backend = "unavailable"
        vector_error = str(exc)

    require_native_seekdb = os.getenv("LECTRA_REQUIRE_NATIVE_SEEKDB", "false").lower() == "true"
    vector_healthy = bool(native_available and embedding_configured and vector_error is None)

    storage_payload: dict = {
        "actual_vector_backend": actual_vector_backend,
        "native_available": native_available,
        "embedding_configured": embedding_configured,
    }
    if vector_error is not None:
        storage_payload["error"] = vector_error

    degraded_features: list[str] = []
    if not vector_healthy:
        degraded_features.append("legacy_seekdb_vector_search")

    vector_check: dict = {
        "status": "healthy" if vector_healthy else "degraded",
        "required": require_native_seekdb,
        "actual_vector_backend": actual_vector_backend,
        "native_available": native_available,
        "embedding_configured": embedding_configured,
        "affected_features": ["legacy_seekdb_vector_search"] if not vector_healthy else [],
    }
    if vector_error is not None:
        vector_check["error"] = vector_error

    critical_healthy = (
        db_check["status"] == "healthy"
        and storage_check["status"] == "healthy"
        and (not require_native_seekdb or vector_healthy)
    )

    if not critical_healthy:
        overall_status = "unhealthy"
        status_code = 503
    elif degraded_features:
        overall_status = "degraded"
        status_code = 200
    else:
        overall_status = "healthy"
        status_code = 200

    payload = {
        "status": overall_status,
        "version": current_settings.app_version,
        "critical_dependencies_healthy": critical_healthy,
        "degraded_features": degraded_features,
        "dependencies": {
            "database": db_check,
            "file_storage": storage_check,
            "vector_search": vector_check,
        },
        "storage": storage_payload,
    }
    return status_code, payload


# Liveness probe (process is alive; never fails on optional/external services)
@app.get("/health/live")
async def liveness_check():
    current_settings = get_settings()
    return JSONResponse(
        status_code=200,
        content={
            "status": "alive",
            "version": current_settings.app_version,
        },
    )


# Readiness probe (critical dependencies must be healthy; optional integrations reported accurately)
@app.get("/health/ready")
async def readiness_check():
    status_code, payload = await _build_readiness_report()
    return JSONResponse(status_code=status_code, content=payload)


# Primary health endpoint (consumed by Docker HEALTHCHECK, Cloud Run, and monitoring)
@app.get("/health")
async def health_check():
    status_code, payload = await _build_readiness_report()
    return JSONResponse(status_code=status_code, content=payload)


# 向量存储统计
@app.get("/api/stats")
async def get_stats():
    from .dependencies import get_vector_store
    vector_store = get_vector_store()
    return await vector_store.get_stats()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug
    )
