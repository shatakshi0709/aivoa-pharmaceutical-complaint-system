from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/api/auth/login', auto_error=False)

_CREDENTIALS_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail='Could not validate credentials',
    headers={'WWW-Authenticate': 'Bearer'},
)


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    if token is None:
        raise _CREDENTIALS_ERROR
    try:
        payload = decode_access_token(token)
    except InvalidTokenError:
        raise _CREDENTIALS_ERROR

    user_id = payload.get('sub')
    if user_id is None:
        raise _CREDENTIALS_ERROR

    user = db.query(User).filter(User.id == int(user_id)).first()
    if user is None or not user.is_active:
        raise _CREDENTIALS_ERROR
    return user


def require_roles(*allowed_roles: UserRole):
    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='You do not have permission to perform this action',
            )
        return current_user

    return _dependency
