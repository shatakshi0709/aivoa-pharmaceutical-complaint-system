from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.complaints import router as complaints_router
from app.api.routes.copilot import router as copilot_router
from app.api.routes.uploads import router as uploads_router
from app.core.config import get_settings
from app.database.config import SessionLocal, init_db
from app.services.user_service import create_user, get_user_by_email

settings = get_settings()


def _bootstrap_initial_admin() -> None:
    """Create the first ADMIN account from env vars if none exists yet.
    No-op unless INITIAL_ADMIN_EMAIL/INITIAL_ADMIN_PASSWORD are set, so no
    credentials are ever hardcoded here."""
    if not settings.initial_admin_email or not settings.initial_admin_password:
        return

    from app.models.user import UserRole
    from app.schemas.user import UserRegister

    db = SessionLocal()
    try:
        if get_user_by_email(db, settings.initial_admin_email) is None:
            create_user(
                db,
                UserRegister(
                    email=settings.initial_admin_email,
                    password=settings.initial_admin_password,
                    full_name=settings.initial_admin_name,
                ),
                role=UserRole.ADMIN,
            )
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _bootstrap_initial_admin()
    yield


app = FastAPI(title='AIVOA Complaint System', version='1.0.0', lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(',') if origin.strip()],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

app.include_router(auth_router, prefix='/api')
app.include_router(complaints_router, prefix='/api')
app.include_router(copilot_router, prefix='/api')
app.include_router(uploads_router, prefix='/api')


@app.get('/api/health')
def health_check():
    return {'status': 'ok', 'service': 'aivoa-backend'}
