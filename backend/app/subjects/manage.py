from pathlib import Path

from sqlalchemy.orm import Session

from app.documents import service as documents_service

from . import service as subjects_service
from .schemas import SubjectDeleteResult, SubjectDetail

class SubjectStateError(Exception):
    """처리 중인 자료가 있어 지금은 할 수 없는 작업. 사용자에게 그대로 봉여줄 수 있다."""


def list_subject_details(db: Session, user_id: int) -> list[SubjectDetail]:
    timetables = subjects_service.timetable_counts(db, user_id)
    documents = documents_service.count_by_subject(db, user_id)
    return [
        SubjectDetail(
            id=s.id,
            name=s.name,
            notion_page_id=s.notion_page_id,
            timetable_count=timetables.get(s.id, 0),
            document_count=documents.get(s.id, 0),
        )
        for s in subjects_service.list_subjects(db, user_id)
    ]


def delete_subject(
    db: Session, user_id: int, subject_id: int, move_to: int | None
) -> SubjectDeleteResult:
    """자료가 있으면 move_to 과목으로 옮기고, move_to가 없으면 자료도 함께 지운다.
    시간표는 항상 함께 지워진다. 전부 한 트랜잭션이다."""
    subject = subjects_service.get_owned_subject(db, user_id, subject_id)
    if subject is None:
        raise LookupError("과목을 찾을 수 없습니다.")

    docs = documents_service.list_in_subject(db, subject.id)
    if any(documents_service.is_busy(d) for d in docs):
        raise SubjectStateError(
            "처리 중인 자료가 있어 지금은 삭제할 수 없습니다. "
            "요약 중이면 중지하고, 추출 중이면 끝날 때까지 기다려 주세요."
        )

    moved = deleted = 0
    paths: list[str] = []
    if docs and move_to is not None:
        if move_to == subject.id:
            raise ValueError("같은 과목으로는 이동할 수 없습니다.")
        target = subjects_service.get_owned_subject(db, user_id, move_to)
        if target is None:
            raise LookupError("이동할 과목을 찾을 수 없습니다.")
        documents_service.move_documents(docs, target.id)
        moved = len(docs)
    elif docs:
        paths = documents_service.remove_documents(db, docs)
        deleted = len(docs)

    db.flush()
    db.delete(subject)
    db.commit()

    for path in paths:
        Path(path).unlink(missing_ok=True)
    return SubjectDeleteResult(moved_documents=moved, deleted_documents=deleted)