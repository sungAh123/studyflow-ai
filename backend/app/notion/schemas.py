from pydantic import BaseModel, Field


class PageOut(BaseModel):
    id: str
    title: str
    url: str | None = None
    parent_page_id: str | None = None


class ConnectionStatus(BaseModel):
    connected: bool
    workspace_name: str | None = None
    parent_page_id: str | None = None
    parent_page_title: str | None = None
    parent_ok: bool = False  # 부모 페이지가 설정돼 있고 실제로 접근 가능한지
    message: str | None = None


class ParentSelect(BaseModel):
    page_id: str = Field(min_length=1, max_length=64)


class SaveResult(BaseModel):
    note_page_id: str
    note_url: str | None = None
    subject_page_id: str
    updated: bool  # True면 기존 노트를 갱신, False면 새로 만듦