import asyncio
import os
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from database import Database, UserRole, get_or_create_user, get_user_by_telegram_id
from routers.admin import create_admin_router
from routers.sessions import create_sessions_router
from routers.stats import create_stats_router
from routers.student import create_student_router
from routers.tasks import create_tasks_router
from routers.users import create_users_router
from services.student_groups import ensure_direction_groups
from services.schedule_events import sync_group_weekly_events
from services.webapp_static import (
    NO_STORE_HEADERS,
    WEBAPP_DIST_DIR,
    is_webapp_static_path,
    webapp_build_version,
    webapp_index_path,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

BASE_DIR = Path(__file__).resolve().parent
MEDIA_DIR = BASE_DIR / "static" / "media"
LEGACY_MEDIA_DIR = BASE_DIR / "web_app" / "public" / "fipi_media"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
LEGACY_MEDIA_DIR.mkdir(parents=True, exist_ok=True)


def _webapp_file_response(path: Path) -> FileResponse:
    return FileResponse(path, headers=dict(NO_STORE_HEADERS))

database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
db = Database(database_url)
ADMIN_TELEGRAM_ID = int(os.getenv("ADMIN_TELEGRAM_ID", "6103323186"))

# Пути API / служебные — не отдаём как SPA.
_API_PREFIXES = (
    "api",
    "media",
    "fipi_media",
    "health",
    "docs",
    "redoc",
    "openapi.json",
)


async def _ensure_admin_user() -> None:
    async for session in db.get_session():
        user = await get_user_by_telegram_id(session, ADMIN_TELEGRAM_ID)
        if user is None:
            user = await get_or_create_user(
                session,
                telegram_id=ADMIN_TELEGRAM_ID,
                first_name="Admin",
            )
        if user.role != UserRole.ADMIN:
            user.role = UserRole.ADMIN
            await session.commit()


async def _ensure_direction_groups() -> None:
    async for session in db.get_session():
        groups = await ensure_direction_groups(session)
        for group in groups:
            try:
                await sync_group_weekly_events(
                    session,
                    group["group_id"],
                    weeks_ahead=4,
                )
            except ValueError:
                continue


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.create_tables()
    await _ensure_admin_user()
    await _ensure_direction_groups()
    yield
    await db.close()


app = FastAPI(title="Tutor Bot API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("API_CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


@app.middleware("http")
async def enforce_request_timeout(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)

    try:
        timeout_seconds = float(os.getenv("API_REQUEST_TIMEOUT_SECONDS", "60"))
        return await asyncio.wait_for(call_next(request), timeout=timeout_seconds)
    except TimeoutError:
        return JSONResponse(
            status_code=504,
            content={"detail": "Request timed out"},
        )


@app.middleware("http")
async def disable_webapp_static_cache(request: Request, call_next):
    """Telegram WebView агрессивно кэширует index/js/css — запрещаем store."""
    response = await call_next(request)
    if is_webapp_static_path(request.url.path):
        for key, value in NO_STORE_HEADERS.items():
            response.headers[key] = value
    return response


app.include_router(create_tasks_router(db))
app.include_router(create_stats_router(db))
app.include_router(create_sessions_router(db))
app.include_router(create_users_router(db))
app.include_router(create_admin_router(db))
app.include_router(create_student_router(db))

app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")
app.mount("/fipi_media", StaticFiles(directory=LEGACY_MEDIA_DIR), name="fipi_media")


@app.get("/health")
async def health() -> dict[str, str | bool]:
    index = webapp_index_path()
    return {
        "status": "ok",
        "webapp_dist": index is not None,
        "webapp_dist_dir": str(WEBAPP_DIST_DIR),
        "webapp_build": webapp_build_version(),
    }


@app.api_route("/", methods=["GET", "HEAD"])
async def root():
    """Корень туннеля / WebApp: отдаём SPA из web_app/dist, иначе JSON-статус API."""
    index = webapp_index_path()
    if index is not None:
        return _webapp_file_response(index)
    return {
        "status": "ok",
        "service": "Tutor Bot API",
        "health": "/health",
        "docs": "/docs",
        "webapp_dist": False,
        "webapp_dist_dir": str(WEBAPP_DIST_DIR),
        "hint": "Соберите фронтенд: cd web_app && npm run build",
    }


# Сборка Vite: /assets/*.js|css — явный роут вместо mount, чтобы всегда слать no-store.
_webapp_assets = WEBAPP_DIST_DIR / "assets"


@app.api_route("/assets/{file_path:path}", methods=["GET", "HEAD"])
async def webapp_assets(file_path: str):
    if not _webapp_assets.is_dir():
        raise HTTPException(status_code=404, detail="Not Found")
    candidate = (_webapp_assets / file_path).resolve()
    try:
        candidate.relative_to(_webapp_assets.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Not Found") from exc
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Not Found")
    return _webapp_file_response(candidate)


@app.api_route("/vite.svg", methods=["GET", "HEAD"])
async def webapp_vite_svg():
    path = WEBAPP_DIST_DIR / "vite.svg"
    if path.is_file():
        return _webapp_file_response(path)
    raise HTTPException(status_code=404, detail="Not Found")


@app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
async def spa_fallback(full_path: str):
    """SPA fallback для deep-link'ов WebApp (не перехватывает /api и статику)."""
    first = (full_path or "").split("/", 1)[0]
    if first in _API_PREFIXES or first == "assets":
        raise HTTPException(status_code=404, detail="Not Found")

    candidate = (WEBAPP_DIST_DIR / full_path).resolve()
    try:
        candidate.relative_to(WEBAPP_DIST_DIR.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Not Found") from exc

    if candidate.is_file():
        return _webapp_file_response(candidate)

    index = webapp_index_path()
    if index is not None:
        return _webapp_file_response(index)

    raise HTTPException(status_code=404, detail="Not Found")
