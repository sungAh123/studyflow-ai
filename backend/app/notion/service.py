from sqlalchemy.orm import Session
from pathlib import Path

from app.auth import service as auth_service
from app.auth.models import User
from app.documents import service as documents_service
from app.documents.models import DocStatus
from app.subjects import service as subjects_service
from app.subjects.models import Subject
from app.summaries import service as summaries_service

from .blocks import build_note_blocks, note_title
from .client import NotionClient, NotionError, NotionNotFoundError
from .schemas import ConnectionStatus, PageOut, SaveResult

PARENT_LOST_MESSAGE = "선택한 부모 페이지에 접근할 수 없습니다. 부모 페이지를 다시 선택해 주세요."


class NoteError(Exception):
    """전체 상태에서는 저장할 수 없는 경우. 사용자에게 그대로 보여줄 수 있다."""


def _client(user: User) -> NotionClient:
    return NotionClient(auth_service.get_access_token(user))


# --- 연결 확인 ---

def get_status(user: User) -> ConnectionStatus:
    """연결 문제는 오류로 올리지 않고 상태로 돌려줘 화면이 안내를 띄우게 함"""
    status = ConnectionStatus(
        connected=False,
        workspace_name=user.workspace_name,
        parent_page_id=user.notion_parent_page_id,
    )
    with _client(user) as client:
        try:
            client.me()
        except NotionError as e:    # 토큰 만료/해제와 네트워크 오류
            status.message = str(e)
            return status
        status.connected = True

        if not user.notion_parent_page_id:
            status.message = "노트를 저장할 부모 페이지를 선택해 주세요."
            return status
        try:
            page = client.find_page(user.notion_parent_page_id)
        except NotionError as e:
            status.message = str(e)
            return status
        if page is None:
            status.message = PARENT_LOST_MESSAGE
        else:
            status.parent_ok = True
            status.parent_page_title = client.title_of(page)
    return status


# --- 부모 페이지 검색/선택 ---

def list_pages(user: User, query: str = "") -> list[PageOut]:
    """사용자가 로그인 때 공유한 페이지 목록. 이 서비스가 만든 과목/노트 페이지도 섞여 나온다."""
    with _client(user) as client:
        return [PageOut(**p) for p in client.search_pages(query)]


def set_parent(db: Session, user: User, page_id: str) -> None:
    with _client(user) as client:
        page = client.find_page(page_id)
    if page is None:
        raise NotionNotFoundError("해당 페이지를 찾을 수 없거나 접근 권한이 없습니다.")

    if page_id != user.notion_parent_page_id:
        # 새 부모 아래에 과목·노트 페이지를 새로 만들도록 기존 연결을 끊는다.
        # 이전 부모 아래의 Notion 페이지는 그대로 남는다(지우지 않는다).
        subjects_service.clear_notion_page_ids(db, user.id)
        summaries_service.clear_notion_page_ids(db, user.id)
    auth_service.set_notion_parent(db, user, page_id)   # 위 변경분과 함께 커밋


# --- save ---

def _ensure_subject_page(
    db: Session, client: NotionClient, user: User, subject: Subject
) -> str:
    title = subject.name[:100]
    if subject.notion_page_id:
        page = client.find_page(subject.notion_page_id)
        if page is not None:
            if client.title_of(page) != title:  # 과목 이름을 바꾼 경우
                client.update_title(page["id"], title)
            return page["id"]
    page = client.create_page(user.notion_parent_page_id, title)
    subjects_service.set_notion_page_id(db, subject, page["id"])  # 노트 저장이 실패해도 재사용
    return page["id"]


def save_note(db: Session, user: User, document_id: int) -> SaveResult:
    doc = documents_service.get_document(db, user.id, document_id)
    if doc is None:
        raise LookupError("자료를 찾을 수 없습니다.")
    if doc.status != DocStatus.DONE:
        raise NoteError("요약이 끝난 자료만 Notion에 저장할 수 있습니다.")
    summary = summaries_service.get_summary(db, user.id, document_id)
    if summary is None:
        raise NoteError("요약 결과가 없습니다. 먼저 요약해 주세요.")
    subject = subjects_service.get_owned_subject(db, user.id, doc.subject_id)
    if subject is None:
        raise LookupError("과목을 찾을 수 없습니다.")
    if not user.notion_parent_page_id:
        raise NoteError("노트를 저장할 부모 페이지를 먼저 선택해 주세요.")

    title = Path(doc.filename).stem if doc.filename else "제목 없음"
    tables = [
    (page, doc.pages_text[page - 1])
        for value in (doc.table_pages or [])
        if str(value).isdigit()
        for page in [int(value)]
        if 1 <= page <= len(doc.pages_text or [])
    ]
    blocks = build_note_blocks(summary.overview, summary.sections, summary.terms, tables)

    with _client(user) as client:
        if not client.page_exists(user.notion_parent_page_id):
            raise NoteError(PARENT_LOST_MESSAGE)
        subject_page_id = _ensure_subject_page(db, client, user, subject)

        existing = (
            client.find_page(summary.notion_page_id) if summary.notion_page_id else None
        )
        if existing is not None:
            # 갱신: 페이지 ID와 URL은 유지하고 제목과 내용만 교체한다.
            # 도중에 실패하면 페이지가 비어 있을 수 있지만, 다시 저장하면 채워진다.
            client.update_title(existing["id"], title)
            client.clear_children(existing["id"])
            client.append_blocks(existing["id"], blocks)
            return SaveResult(
                note_page_id=existing["id"],
                note_url=existing.get("url"),
                subject_page_id=subject_page_id,
                updated=True,
            )

        page = client.create_page(subject_page_id, title, blocks)
        summaries_service.set_notion_page_id(db, summary, page["id"])
        return SaveResult(
            note_page_id=page["id"],
            note_url=page.get("url"),
            subject_page_id=subject_page_id,
            updated=False,
        )