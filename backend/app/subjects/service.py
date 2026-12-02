from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Subject, Timetable
from .schemas import TimetableIn


class SubjectConflict(Exception):
    """같은 이름의 과목이 이미 있음. 사용자에게 그대로 보여줄 수 있다."""


def get_or_create_subject(db: Session, user_id: int, name: str) -> Subject:
    name = name.strip()
    subject = db.scalars(
        select(Subject).where(Subject.user_id==user_id, Subject.name==name)
    ).first()
    if subject is None:
        subject = Subject(user_id=user_id, name=name)
        db.add(subject)
        db.flush()
    return subject


def list_subjects(db: Session, user_id: int) -> list[Subject]:
    return list(
        db.scalars(
            select(Subject).where(Subject.user_id==user_id).order_by(Subject.name)
        )
    )


def list_timetables(db: Session, user_id: int) -> list[Timetable]:
    return list(
        db.scalars(
            select(Timetable)
            .join(Subject)
            .where(Subject.user_id==user_id)
            .order_by(Timetable.day, Timetable.start_time)
        )
    )


def _get_owned_timetable(db: Session, user_id: int, timetable_id: int) -> Timetable | None:
    return db.scalar(
        select(Timetable)
        .join(Subject)
        .where(Timetable.id==timetable_id, Subject.user_id==user_id)
    )


def create_timetable(db: Session, user_id: int, data: TimetableIn) -> Timetable:
    subject = get_or_create_subject(db, user_id, data.subject_name)
    row = Timetable(
        subject_id=subject.id,
        day=data.day,
        start_time=data.start_time,
        end_time=data.end_time,
    ) 
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_timetable(
    db: Session, user_id: int, timetable_id: int, data: TimetableIn
) -> Timetable | None:
    row = _get_owned_timetable(db, user_id, timetable_id)
    if row is None:
        return None
    row.subject_id = get_or_create_subject(db, user_id, data.subject_name).id
    row.day = data.day
    row.start_time = data.start_time
    row.end_time = data.end_time
    db.commit()
    db.refresh(row)
    return row


def delete_timetable(db: Session, user_id: int, timetable_id: int) -> bool:
    row = _get_owned_timetable(db, user_id, timetable_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def get_owned_subject(db: Session, user_id: int, subject_id: int) -> Subject | None:
    return db.scalar(
        select(Subject).where(Subject.id==subject_id, Subject.user_id==user_id)
    )


def set_notion_page_id(db: Session, subject: Subject, page_id: str) -> None:
    subject.notion_page_id = page_id
    db.commit()


def clear_notion_page_ids(db: Session, user_id: int) -> None:
    """부모 페이지가 바뀔 때 호출한다. 커밋은 호출하는 쪽에서 한다."""
    for subject in db.scalars(
        select(Subject).where(Subject.user_id == user_id, Subject.notion_page_id.is_not(None))
    ):
        subject.notion_page_id = None


def timetable_counts(db: Session, user_id: int) -> dict[int, int]:
    rows = db.execute(
        select(Timetable.subject_id, func.count())
        .join(Subject, Timetable.subject_id == Subject.id)
        .where(Subject.user_id == user_id)
        .group_by(Timetable.subject_id)
    )
    return {subject_id: n for subject_id, n in rows}


def rename_subject(db: Session, user_id: int, subject_id: int, name: str) -> Subject | None:
    subject = get_owned_subject(db, user_id, subject_id)
    if subject is None:
        return None
    clash = db.scalar(
        select(Subject.id).where(
            Subject.user_id == user_id, Subject.name == name, Subject.id != subject_id
        )
    )
    if clash is not None:
        raise SubjectConflict("같은 이름의 과목이 이미 있습니다.")
    subject.name = name
    db.commit()
    db.refresh(subject)
    return subject