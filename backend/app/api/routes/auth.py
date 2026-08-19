from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.core.security import create_access_token
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.user import Token, UserLogin, UserRead, UserRegister
from app.services.user_service import authenticate_user, create_user, get_user_by_email

router = APIRouter(prefix='/auth', tags=['Auth'])


class AdminUserCreate(UserRegister):
    role: UserRole = UserRole.SUBMITTER


@router.post('/register', status_code=status.HTTP_201_CREATED, response_model=Token)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    if get_user_by_email(db, payload.email) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Email is already registered')

    # Public self-registration always creates a SUBMITTER account; elevated
    # roles (QA_REVIEWER/ADMIN) can only be granted by an existing admin.
    user = create_user(db, payload)
    token = create_access_token(subject=str(user.id), role=user.role.value)
    return Token(access_token=token, user=UserRead.model_validate(user))


@router.post('/login', response_model=Token)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    user = authenticate_user(db, payload.email, payload.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Incorrect email or password')

    token = create_access_token(subject=str(user.id), role=user.role.value)
    return Token(access_token=token, user=UserRead.model_validate(user))


@router.get('/me', response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)):
    return UserRead.model_validate(current_user)


@router.post(
    '/admin/users',
    status_code=status.HTTP_201_CREATED,
    response_model=UserRead,
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)
def admin_create_user(payload: AdminUserCreate, db: Session = Depends(get_db)):
    """Admin-only: create a user with any role (QA_REVIEWER/ADMIN included).
    Public /register always creates SUBMITTER accounts to avoid privilege escalation."""
    if get_user_by_email(db, payload.email) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Email is already registered')

    user = create_user(db, payload, role=payload.role)
    return UserRead.model_validate(user)
