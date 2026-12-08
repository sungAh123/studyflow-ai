import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.subjects.models import Subject
from app.summaries.models import Summary
from app.notion.blocks import WARNING_TEXT
from tests.test_summaries import summarize


@pytest.fixture
def done_doc(extracted_doc, fake_llm, chunk_json):
    """요약까지 끝난 문서 ID를 만든다. summary_kwargs는 chunk_json에 그대로 전달된다."""

    def _make(client, subject_name="운영체제", **summary_kwargs):
        doc_id = extracted_doc(client, subject_name=subject_name)
        fake_llm.responses = [chunk_json(**summary_kwargs)]
        assert summarize(client, doc_id)["status"] == "done"
        return doc_id

    return _make


@pytest.fixture
def parent_id(client, fake_notion):
    pid = fake_notion.add_page("강의 노트")
    assert client.put("/api/notion/parent", json={"page_id": pid}).status_code == 204
    return pid


def save(client, doc_id):
    return client.post(f"/api/notion/documents/{doc_id}")


def saved_ids():
    """(과목 페이지 ID, 노트 페이지 ID). 사용자·과목·요약이 각각 하나일 때만 쓴다."""
    with SessionLocal() as db:
        return (
            db.scalar(select(Subject.notion_page_id)),
            db.scalar(select(Summary.notion_page_id)),
        )


# ---- 로그인 ----

def test_endpoints_require_login(anon_client):
    assert anon_client.get("/api/notion/status").status_code == 401
    assert anon_client.get("/api/notion/pages").status_code == 401
    assert anon_client.put("/api/notion/parent", json={"page_id": "x"}).status_code == 401
    assert anon_client.post("/api/notion/documents/1").status_code == 401


# ---- 연결 확인 ----

def test_status_without_parent(client, fake_notion):
    body = client.get("/api/notion/status").json()

    assert body["connected"] is True
    assert body["parent_ok"] is False
    assert body["workspace_name"] == "테스트 워크스페이스"
    assert "부모 페이지" in body["message"]


def test_status_with_parent(client, fake_notion, parent_id):
    body = client.get("/api/notion/status").json()

    assert body["connected"] is True
    assert body["parent_ok"] is True
    assert body["parent_page_id"] == parent_id
    assert body["parent_page_title"] == "강의 노트"


def test_status_reports_invalid_token_as_state_not_error(client, fake_notion):
    fake_notion.token_valid = False

    res = client.get("/api/notion/status")

    assert res.status_code == 200
    assert res.json()["connected"] is False
    assert "다시 로그인" in res.json()["message"]


def test_status_when_parent_page_was_deleted(client, fake_notion, parent_id):
    fake_notion.archive(parent_id)

    body = client.get("/api/notion/status").json()

    assert body["connected"] is True
    assert body["parent_ok"] is False
    assert "접근할 수 없습니다" in body["message"]


def test_each_user_calls_notion_with_own_token(client, make_client, fake_notion):
    other = make_client(notion_user_id="notion-user-2", name="김철수", token="secret_other")

    client.get("/api/notion/status")
    other.get("/api/notion/status")

    # 저장된 값은 암호화돼 있으므로, 복호화된 원래 토큰으로 호출됐는지 확인한다.
    assert fake_notion.tokens_seen == ["secret_access_token", "secret_other"]


# ---- 페이지 검색·부모 선택 ----

def test_list_pages_filters_and_hides_deleted(client, fake_notion):
    fake_notion.add_page("운영체제 정리")
    fake_notion.add_page("데이터베이스")
    gone = fake_notion.add_page("지워진 페이지")
    fake_notion.archive(gone)

    titles = [p["title"] for p in client.get("/api/notion/pages").json()]
    found = client.get("/api/notion/pages", params={"query": "운영"}).json()

    assert sorted(titles) == ["데이터베이스", "운영체제 정리"]
    assert [p["title"] for p in found] == ["운영체제 정리"]


def test_list_pages_includes_real_parent_ids_and_search_ancestors(client, fake_notion):
    root = fake_notion.add_page("강의 노트")
    subject = fake_notion.add_page("운영체제", parent_id=root)
    child = fake_notion.add_page("운영체제 1주차", parent_id=subject)

    all_pages = client.get("/api/notion/pages").json()
    assert {page["id"]: page["parent_page_id"] for page in all_pages} == {
        root: None,
        subject: root,
        child: subject,
    }
    assert not any(path in {f"/v1/pages/{root}", f"/v1/pages/{subject}"} for _, path in fake_notion.requests)

    matches = client.get("/api/notion/pages", params={"query": "1주차"}).json()
    assert {page["id"]: page["parent_page_id"] for page in matches} == {
        child: subject,
        subject: root,
        root: None,
    }


def test_list_pages_with_invalid_token_returns_401(client, fake_notion):
    fake_notion.token_valid = False

    res = client.get("/api/notion/pages")

    assert res.status_code == 401
    assert "다시 로그인" in res.json()["detail"]


def test_list_pages_notion_failure_returns_502(client, fake_notion):
    fake_notion.fail("POST", "/v1/search")

    assert client.get("/api/notion/pages").status_code == 502


def test_select_parent_rejects_missing_deleted_or_empty(client, fake_notion):
    gone = fake_notion.add_page("지워진 페이지")
    fake_notion.archive(gone)

    assert client.put("/api/notion/parent", json={"page_id": "nope"}).status_code == 404
    assert client.put("/api/notion/parent", json={"page_id": gone}).status_code == 404
    assert client.put("/api/notion/parent", json={"page_id": ""}).status_code == 422


# ---- 저장: 거절 조건 ----

def test_save_requires_finished_summary(client, fake_notion, parent_id, extracted_doc):
    doc_id = extracted_doc(client)  # 추출만 끝나고 요약은 안 한 문서

    res = save(client, doc_id)

    assert res.status_code == 400
    assert "요약이 끝난" in res.json()["detail"]


def test_save_requires_parent_page(client, fake_notion, done_doc):
    res = save(client, done_doc(client))

    assert res.status_code == 400
    assert "부모 페이지" in res.json()["detail"]
    assert fake_notion.alive_pages() == []


def test_save_missing_document_returns_404(client, fake_notion, parent_id):
    assert save(client, 9999).status_code == 404


def test_other_user_cannot_save_my_document(client, make_client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    other = make_client(notion_user_id="notion-user-2", name="김철수")

    assert save(other, doc_id).status_code == 404
    assert fake_notion.alive_pages() == [parent_id]


def test_save_with_deleted_parent_returns_400_and_creates_nothing(
    client, fake_notion, parent_id, done_doc
):
    doc_id = done_doc(client)
    fake_notion.archive(parent_id)

    res = save(client, doc_id)

    assert res.status_code == 400
    assert "접근할 수 없습니다" in res.json()["detail"]
    assert fake_notion.children_pages(parent_id) == []


def test_save_with_invalid_token_returns_401(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    fake_notion.token_valid = False

    res = save(client, doc_id)

    assert res.status_code == 401
    assert "다시 로그인" in res.json()["detail"]


# ---- 저장: 생성 ----

def test_save_creates_subject_page_and_note_page(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(
        client,
        summary="운영체제는 자원을 관리한다.",
        title="프로세스",
        points=("프로세스는 실행 중인 프로그램",),
        terms=[("PCB", "프로세스 제어 블록")],
    )

    res = save(client, doc_id)

    assert res.status_code == 200
    body = res.json()
    assert body["updated"] is False
    assert body["note_url"]

    subject_page, note_page = body["subject_page_id"], body["note_page_id"]
    assert fake_notion.title(subject_page) == "운영체제"
    assert fake_notion.parent_of(subject_page) == parent_id
    assert fake_notion.title(note_page) == "lecture"  # 업로드 파일명 lecture.pdf
    assert fake_notion.parent_of(note_page) == subject_page
    assert fake_notion.block_texts(note_page) == [
        WARNING_TEXT,
        "운영체제는 자원을 관리한다.",
        "목차별 핵심",
        "프로세스",
        "프로세스는 실행 중인 프로그램",
        "주요 용어",
        "용어 | 설명",
        "PCB | 프로세스 제어 블록",
        "복습 체크리스트",
        "프로세스",
    ]
    assert saved_ids() == (subject_page, note_page)


def test_documents_of_same_subject_share_one_subject_page(client, fake_notion, parent_id, done_doc):
    first = save(client, done_doc(client)).json()
    second = save(client, done_doc(client)).json()

    assert first["subject_page_id"] == second["subject_page_id"]
    assert first["note_page_id"] != second["note_page_id"]
    assert len(fake_notion.children_pages(first["subject_page_id"])) == 2


def test_different_subjects_get_different_subject_pages(client, fake_notion, parent_id, done_doc):
    a = save(client, done_doc(client, "운영체제")).json()
    b = save(client, done_doc(client, "데이터베이스")).json()

    assert a["subject_page_id"] != b["subject_page_id"]
    assert fake_notion.title(b["subject_page_id"]) == "데이터베이스"


def test_many_terms_become_multiple_tables(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client, terms=[(f"용어{i}", f"설명{i}") for i in range(150)])

    res = save(client, doc_id)

    assert res.status_code == 200
    types = fake_notion.block_types(res.json()["note_page_id"])
    assert types.count("table") == 2


# ---- 저장: 갱신 ----

def test_saving_again_updates_the_same_page(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    first = save(client, doc_id).json()
    block_count = len(fake_notion.block_types(first["note_page_id"]))

    second = save(client, doc_id).json()

    assert second["updated"] is True
    assert second["note_page_id"] == first["note_page_id"]
    assert second["subject_page_id"] == first["subject_page_id"]
    assert len(fake_notion.alive_pages()) == 3  # 부모, 과목, 노트
    assert len(fake_notion.block_types(first["note_page_id"])) == block_count


def test_resummarize_then_save_replaces_content(
    client, fake_notion, parent_id, done_doc, fake_llm, chunk_json
):
    doc_id = done_doc(client, summary="처음 요약")
    first = save(client, doc_id).json()

    fake_llm.responses = [chunk_json(summary="다시 만든 요약")]
    assert summarize(client, doc_id)["status"] == "done"
    second = save(client, doc_id).json()

    assert second["updated"] is True  # 재요약해도 노트 페이지 ID가 유지된다
    assert second["note_page_id"] == first["note_page_id"]
    texts = fake_notion.block_texts(second["note_page_id"])
    assert "다시 만든 요약" in texts
    assert "처음 요약" not in texts


def test_note_deleted_in_notion_is_created_again(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    first = save(client, doc_id).json()
    fake_notion.archive(first["note_page_id"])

    second = save(client, doc_id).json()

    assert second["updated"] is False
    assert second["note_page_id"] != first["note_page_id"]
    assert second["subject_page_id"] == first["subject_page_id"]
    assert saved_ids() == (second["subject_page_id"], second["note_page_id"])


def test_subject_page_deleted_in_notion_is_created_again(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    first = save(client, doc_id).json()
    fake_notion.archive(first["subject_page_id"])
    fake_notion.archive(first["note_page_id"])  # Notion에서 과목 페이지를 지우면 노트도 함께 지워진 상황

    second = save(client, doc_id).json()

    assert second["subject_page_id"] != first["subject_page_id"]
    assert fake_notion.parent_of(second["subject_page_id"]) == parent_id
    assert fake_notion.parent_of(second["note_page_id"]) == second["subject_page_id"]


# ---- 부모 변경 ----

def test_changing_parent_resets_links_and_recreates_pages(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    first = save(client, doc_id).json()
    new_parent = fake_notion.add_page("새 부모")

    assert client.put("/api/notion/parent", json={"page_id": new_parent}).status_code == 204

    assert saved_ids() == (None, None)
    second = save(client, doc_id).json()
    assert second["updated"] is False
    assert second["subject_page_id"] != first["subject_page_id"]
    assert fake_notion.parent_of(second["subject_page_id"]) == new_parent
    assert fake_notion.is_alive(first["note_page_id"])  # 이전 부모 아래 페이지는 지우지 않는다


def test_selecting_same_parent_again_keeps_links(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    first = save(client, doc_id).json()

    assert client.put("/api/notion/parent", json={"page_id": parent_id}).status_code == 204

    assert saved_ids() == (first["subject_page_id"], first["note_page_id"])
    assert save(client, doc_id).json()["updated"] is True


# ---- 실패와 재시도 ----

def test_failed_note_creation_keeps_subject_page_for_retry(client, fake_notion, parent_id, done_doc):
    doc_id = done_doc(client)
    fake_notion.fail("POST", "/v1/pages", after=1)  # 과목 페이지는 만들고 노트 생성에서 실패

    res = save(client, doc_id)

    assert res.status_code == 502
    subject_page, note_page = saved_ids()
    assert subject_page and note_page is None

    retry = save(client, doc_id)

    assert retry.status_code == 200
    assert retry.json()["subject_page_id"] == subject_page  # 과목 페이지를 다시 만들지 않는다
    assert len(fake_notion.alive_pages()) == 3


# ---- 큰 요약 ----

def test_large_summary_is_split_to_fit_notion_limits(
    client, fake_notion, parent_id, extracted_doc, fake_llm
):
    doc_id = extracted_doc(client)
    fake_llm.responses = [
        {
            "summary": "요" * 4500,
            "sections": [{"title": f"주제 {i}", "points": ["핵심"]} for i in range(120)],
            "terms": [],
        }
    ]
    assert summarize(client, doc_id)["status"] == "done"

    first = save(client, doc_id)

    assert first.status_code == 200  # 가짜 서버가 100개·2000자·중첩 제한을 넘으면 400을 돌려준다
    note = first.json()["note_page_id"]
    # 경고, 목차, 구분선, 요약, 구분선, 제목, 토글 120개, 구분선, 제목, 체크박스 120개
    assert len(fake_notion.block_types(note)) == 248
    assert fake_notion.block_texts(note)[1] == "요" * 4500
    append_path = ("PATCH", f"/v1/blocks/{note}/children")
    assert fake_notion.requests.count(append_path) == 2  # 생성 때 첫 묶음, 나머지 묶음 2번
    second = save(client, doc_id)

    assert second.status_code == 200
    assert second.json()["updated"] is True
    assert len(fake_notion.block_types(note)) == 248
    assert fake_notion.requests.count(append_path) == 5


def test_section_with_over_100_points_becomes_two_toggles(
    client, fake_notion, parent_id, done_doc
):
    doc_id = done_doc(client, title="긴 소주제", points=tuple(f"핵심 {i}" for i in range(150)))

    res = save(client, doc_id)

    assert res.status_code == 200
    texts = fake_notion.block_texts(res.json()["note_page_id"])
    assert "긴 소주제" in texts and "긴 소주제 (2)" in texts
    assert "핵심 149" in texts