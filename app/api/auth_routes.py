from fastapi import APIRouter, Depends, HTTPException, Response

from app import db
from app.api.deps import COOKIE_NAME, require_user
from app.auth import create_session_token, verify_password
from app.models import LoginBody

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/login")
def login(body: LoginBody, response: Response):
    user = db.get_user(body.username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_session_token(body.username)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return {"ok": True, "username": body.username}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(user: str = Depends(require_user)):
    return {"username": user}
