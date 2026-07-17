from fastapi import APIRouter, Depends

from app import db
from app.api.deps import require_user

router = APIRouter(prefix="/api", tags=["history"])


@router.get("/history")
def history(limit: int = 50, _user: str = Depends(require_user)):
    return {"items": db.list_history(limit=min(limit, 200))}
