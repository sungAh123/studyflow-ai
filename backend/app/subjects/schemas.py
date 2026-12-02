from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

Day = Literal["월", "화", "수", "목", "금", "토", "일"]
TimeStr = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class TimetableIn(BaseModel):
    subject_name: str = Field(min_length=1, max_length=100)
    day: Day
    start_time: str = TimeStr
    end_time: str = TimeStr

    @field_validator("subject_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("과목명을 입력해 주세요.")
        return v


class TimetableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    subject_id: int
    day: str
    start_time: str
    end_time: str


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    notion_page_id: str | None = None


class SubjectRename(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("과목명을 입력해 주세요.")
        return v


class SubjectDetail(SubjectOut):
    """목록용: 삭제 전 확인창에 보여줄 개수를 포함."""
    timetable_count: int = 0
    document_count: int = 0


class SubjectDeleteResult(BaseModel):
    moved_documents: int
    deleted_documents: int