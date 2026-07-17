from fastapi import Cookie, HTTPException, status

from app.auth import verify_session_token

COOKIE_NAME = "session"


def require_user(session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> str:
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="not logged in"
        )
    user = verify_session_token(session)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session"
        )
    return user
