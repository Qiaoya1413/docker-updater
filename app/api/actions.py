from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_user
from app.docker_service import is_self_container
from app.models import CheckBody, UpdateBody
from app.updater import check_all, check_container, check_container_image

router = APIRouter(prefix="/api", tags=["actions"])


@router.post("/check")
def check(body: CheckBody, _user: str = Depends(require_user)):
    if body.name:
        if is_self_container(body.name):
            raise HTTPException(400, "cannot check/update self")
        return check_container(
            body.name,
            auto_update=body.auto_update,
            tag_strategy=body.tag_strategy,
        )
    return {"results": check_all(auto_update=body.auto_update)}


@router.post("/update/{name}")
def update(
    name: str,
    body: Optional[UpdateBody] = None,
    _user: str = Depends(require_user),
):
    if is_self_container(name):
        raise HTTPException(400, "cannot update self")
    if body and body.target_tag is not None:
        return check_container_image(name, target_tag=body.target_tag)
    strategy = body.tag_strategy if body else None
    return check_container(name, auto_update=True, tag_strategy=strategy)
