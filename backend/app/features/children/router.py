"""Authenticated child profile selection shared across mobile features."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.database import transaction
from app.features.auth.dependencies import current_user_id

from . import repository, service

router = APIRouter(prefix="/api/v1", tags=["Children"])


def get_children_repository():
    return repository


@router.get("/children")
def list_children(response: Response, user=Depends(current_user_id), repo=Depends(get_children_repository)):
    response.headers["Cache-Control"] = "no-store"
    return service.list_children(user, transaction, repo=repo)


@router.delete("/children/{child_id}", status_code=status.HTTP_200_OK)
def delete_child(child_id: UUID, user=Depends(current_user_id), repo=Depends(get_children_repository)):
    try:
        return service.delete_child(child_id, user, transaction, repo=repo)
    except service.ChildNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "CHILD_NOT_FOUND") from error
    except service.ChildNotOwned as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CHILD_NOT_OWNED") from error
