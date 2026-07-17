from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_user
from app.docker_service import is_self_container
from app.models import CheckBody
from app.updater import check_all, check_container

router = APIRouter(prefix="/api", tags=["actions"])


@router.post("/check")
def check(body: CheckBody, _user: str = Depends(require_user)):
    if body.name:
        if is_self_container(body.name):
            raise HTTPException(400, "cannot check/update self")
        return check_container(body.name, auto_update=body.auto_update)
    return {"results": check_all(auto_update=body.auto_update)}


@router.post("/update/{name}")
def update(name: str, _user: str = Depends(require_user)):
    if is_self_container(name):
        raise HTTPException(400, "cannot update self")
    return check_container(name, auto_update=True)
