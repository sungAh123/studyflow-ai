from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import get_current_user
from app.core.db import get_db

from . import manage, service
from .schemas import (
    SubjectDeleteResult,
    SubjectDetail,
    SubjectOut,
    SubjectRename,
    TimetableIn,
    TimetableOut,
)

router = APIRouter(prefix="/api", tags=["subjects"])


@router.get("/subjects", response_model=list[SubjectDetail])
def get_subjects(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return manage.list_subject_details(db, user.id)


@router.get("/timetables", response_model=list[TimetableOut])
def get_timetables(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return service.list_timetables(db, user.id)


@router.post("/timetables", response_model=TimetableOut, status_code=201)
def add_timetable(
    data: TimetableIn, 
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.create_timetable(db, user.id, data)


@router.put("/timetables/{timetable_id}", response_model=TimetableOut)
def edit_timetable(
    timetable_id: int, 
    data: TimetableIn, 
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = service.update_timetable(db, user.id, timetable_id, data)
    if row is None:
        raise HTTPException(404, "시간표를 찾을 수 없습니다.")
    return row


@router.delete("/timetables/{timetable_id}", status_code=204)
def remove_timetable(
    timetable_id: int, 
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not service.delete_timetable(db, user.id, timetable_id): 
        raise HTTPException(404, "시간표를 찾을 수 없습니다.")


@router.put("/subjects/{subject_id}", response_model=SubjectOut)
def rename_subject(
    subject_id: int,
    body: SubjectRename,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        subject = service.rename_subject(db, user.id, subject_id, body.name)
    except service.SubjectConflict as e:
        raise HTTPException(409, str(e))
    if subject is None:
        raise HTTPException(404, "과목을 찾을 수 없습니다.")
    return subject


@router.delete("/subjects/{subject_id}", response_model=SubjectDeleteResult)
def delete_subject(
    subject_id: int,
    move_to: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
): 
    try:
        return manage.delete_subject(db, user.id, subject_id, move_to)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except manage.SubjectStateError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))