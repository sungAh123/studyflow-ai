import logging
import uuid
import multiprocessing
from pathlib import Path
import os
import signal

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from concurrent.futures.process import BrokenProcessPool

from app.core.config import MAX_UPLOAD_MB, EXTRACT_TIMEOUT
from app.core.db import SessionLocal
from app.subjects import service as subjects_service
from app.subjects.models import Subject

from . import extractor
from .models import DocStatus, Document

logger = logging.getLogger("uvicorn.error")
_pool = ProcessPoolExecutor(
    max_workers=1,
    mp_context=multiprocessing.get_context("spawn"),
)

UPLOAD_ROOT = Path("data/uploads")
MAX_BYTES = MAX_UPLOAD_MB * 1024 * 1024
BUSY_STATUSES = (
    DocStatus.UPLOADED,
    DocStatus.EXTRACTING,
    DocStatus.SUMMARIZING,
    DocStatus.CANCELLING,
)


class UploadError(Exception):
    """사용자에게 그대로 보여줄 수 있는 업로드 실패 사유."""


class StateError(Exception):
    """현재 상태에서는 할 수 없는 작업, 사용자에게 그대로 보여줄 수 있다."""


def save_upload(db: Session, user_id: int, subject_id: int, file: UploadFile) -> Document:
    if subjects_service.get_owned_subject(db, user_id, subject_id) is None:
        raise LookupError("과목을 찾을 수 없습니다.")

    name = Path(file.filename or "").name
    if not name.lower().endswith(".pdf"):
        raise UploadError("PDF 파일만 업로드할 수 있습니다.")
    if file.file.read(5) != b"%PDF-":
        raise UploadError("올바른 PDF 파일이 아닙니다.")
    file.file.seek(0)

    dest_dir = UPLOAD_ROOT / str(user_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex}.pdf"

    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := file.file.read(1024*1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UploadError(f"파일 크기는 {MAX_UPLOAD_MB}MB 이하여야 합니다.")
                out.write(chunk)
    except UploadError:
        dest.unlink(missing_ok=True)
        raise

    doc = Document(subject_id=subject_id, filename=name[:255], stored_path=str(dest))
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def list_documents(db: Session, user_id: int, subject_id: int | None = None) -> list[Document]:
    stmt = (
        select(Document)
        .join(Subject, Document.subject_id==Subject.id)
        .where(Subject.user_id==user_id)
        .order_by(Document.created_at.desc())
    )
    if subject_id is not None:
        stmt = stmt.where(Document.subject_id==subject_id)
    return list(db.scalars(stmt))


def get_document(db: Session, user_id: int, document_id: int) -> Document | None:
    return db.scalar(
        select(Document)
        .join(Subject, Document.subject_id==Subject.id)
        .where(Document.id==document_id, Subject.user_id==user_id)
    )


def delete_document(db: Session, user_id: int, document_id: int) -> bool:
    doc = get_document(db, user_id, document_id)
    if doc is None:
        return False
    if doc.status in BUSY_STATUSES:
        raise StateError(
            "처리 중인 자료는 삭제할 수 없습니다."
            "요약 중이면 먼저 중지하고, 추출 중이면 끝날 때까지 기다려 주세요."
        )
    Path(doc.stored_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    return True


def start_reextraction(db: Session, user_id: int, document_id: int) -> Document:
    doc = get_document(db, user_id, document_id)
    if doc is None:
        raise LookupError("자료를 찾을 수 없습니다.")
    if doc.status != DocStatus.FAILED:
        raise StateError("실패한 자료만 다시 추출할 수 있습니다.")
    doc.pages_text = None
    doc.page_count = None
    doc.progress_done = 0
    doc.progress_total = 0
    set_status(db, doc, DocStatus.UPLOADED)
    return doc


def recover_interrupted(db: Session) -> int:
    """서버가 시작될 때 호출한다. 이 시점에는 백그라운드 작업이 살아 있을 수 없으므로
    처리 중으로 남은 문서를 실패로 돌려 다시 시도할 수 있게 한다."""
    rows = list(db.scalars(select(Document).where(Document.status.in_(BUSY_STATUSES))))
    for doc in rows:
        doc.status = DocStatus.FAILED
        doc.error_message = "서버가 재시작되어 처리가 중단되었습니다. 다시 시도해 주세요."
        doc.progress_done = 0
        doc.progress_total = 0
    db.commit()
    return len(rows)


def _new_pool() -> ProcessPoolExecutor:
    return ProcessPoolExecutor(
        max_workers=1,
        mp_context=multiprocessing.get_context("spawn"),
    )


def _extract(path: str) -> list[str]:
    global _pool
    try:
        return _pool.submit(extractor.extract_pages, path).result(timeout=EXTRACT_TIMEOUT)
    except FutureTimeoutError:
        # 멈춘 워커는 취소할 수 없으므로 프로세스를 직접 종료하고 풀을 새로 만든다.
        for proc in list(getattr(_pool, "_processes", {}).values()):
            try:
                os.kill(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = _new_pool()
        raise extractor.ExtractionError(
            "추출 시간이 너무 오래 걸려 중단했습니다. "
            "PDF를 다른 프로그램으로 다시 저장(인쇄 -> PDF로 저장)해서 올려 보세요."
        )
    except BrokenProcessPool:
        _pool = _new_pool()
        raise


def run_extraction(document_id: int) -> None:
    """백그라운드에서 실행되므로 요청 세션이 아닌 자체 세션을 사용한다."""
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        doc.status = DocStatus.EXTRACTING
        doc.error_message = None
        db.commit()

        try:
            pages = _extract(doc.stored_path)
        except extractor.ExtractionError as e:
            doc.status = DocStatus.FAILED
            doc.error_message = str(e)
        except Exception:
            logger.exception("문서 추출 중 예기치 않은 오류 (id=%s)", document_id)
            doc.status = DocStatus.FAILED
            doc.error_message = "처리 중 알 수 없는 오류가 발생했습니다."
        else:
            doc.pages_text = pages
            doc.page_count = len(pages)
            doc.status = DocStatus.EXTRACTED
        db.commit()


def get_for_processing(db: Session, document_id: int) -> Document | None:
    """백그라운드 작업용(소유자 확인 없음.) 요청 경로에서는 get_document를 씀"""
    return db.get(Document, document_id)


def set_status(db: Session, doc: Document, status: str, error: str | None = None) -> None:
    doc.status = status
    doc.error_message = error
    db.commit()