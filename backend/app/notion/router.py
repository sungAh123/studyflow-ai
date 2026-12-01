from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import get_current_user
from app.core.db import get_db

from . import service
from .client import (
    AUTH_MESSAGE,
    NotionAuthError,
    NotionError,
    NotionNotFoundError,
)
from .schemas import ConnectionStatus, PageOut, ParentSelect, SaveResult

router = APIRouter(prefix="/api/notion", tags=["notion"])


def _to_http(e: Exception) -> HTTPException:
    """Notion 쪽 오류를 사용자에게 보여줄 HTTP 오류로 변환"""
    if isinstance(e, NotionAuthError):
        return HTTPException(401, AUTH_MESSAGE)
    if isinstance(e, NotionNotFoundError):
        return HTTPException(404, str(e))
    return HTTPException(502, str(e))


@router.get("/status", response_model=ConnectionStatus)
def get_status(user: User = Depends(get_current_user)):
    return service.get_status(user)


@router.get("/pages", response_model=list[PageOut])
def list_pages(query: str = "", user: User = Depends(get_current_user)):
    try:
        return service.list_pages(user, query)
    except NotionError as e:
        raise _to_http(e)


@router.put("/parent", status_code=204)
def select_parent(
    body: ParentSelect,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        service.set_parent(db, user, body.page_id)
    except NotionError as e:
        raise _to_http(e)


@router.post("/documents/{document_id}", response_model=SaveResult)
def save_note(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.save_note(db, user, document_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except service.NotionError as e:
        raise HTTPException(400, str(e))
    except NotionError as e:
        raise _to_http(e)