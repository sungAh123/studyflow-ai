import json
from types import SimpleNamespace

import httpx
import pytest

from app.notion import client as client_module
from app.notion.blocks import paragraph
from app.notion.client import (
    NotionAuthError,
    NotionClient,
    NotionError,
    NotionNotFoundError,
)


def make_client(handler):
    return NotionClient("test-token", transport=httpx.MockTransport(handler))


def reply(data, status=200, headers=None):
    return httpx.Response(status, json=data, headers=headers)


def body_of(request):
    return json.loads(request.content) if request.content else {}


@pytest.fixture
def sleeps(monkeypatch):
    """time.sleep을 기록만 하는 가짜로 바꿔 재시도 테스트가 느려지지 않게 한다."""
    calls = []
    monkeypatch.setattr(client_module, "time", SimpleNamespace(sleep=calls.append))
    return calls


def test_sends_auth_and_version_headers():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["version"] = request.headers["Notion-Version"]
        seen["path"] = request.url.path
        return reply({"object": "user"})

    with make_client(handler) as c:
        c.me()

    assert seen == {
        "auth": "Bearer test-token",
        "version": client_module.NOTION_VERSION,
        "path": "/v1/users/me",
    }


@pytest.mark.parametrize(
    "status, exc, text",
    [
        (401, NotionAuthError, "다시 로그인"),
        (404, NotionNotFoundError, "찾을 수 없"),
        (403, NotionError, "허용하지 않"),
        (500, NotionError, "서버 오류"),
        (400, NotionError, "거부"),
    ],
)
def test_http_errors_are_translated(status, exc, text):
    with make_client(lambda r: reply({"code": "x", "message": "m"}, status)) as c:
        with pytest.raises(exc, match=text) as info:
            c.me()

    assert type(info.value) is exc  # 하위 클래스가 아니라 정확히 그 종류여야 한다


def test_non_json_error_body_is_handled():
    with make_client(lambda r: httpx.Response(502, text="<html>bad gateway</html>")) as c:
        with pytest.raises(NotionError, match="서버 오류"):
            c.me()


@pytest.mark.parametrize(
    "error, text",
    [
        (httpx.ReadTimeout("slow"), "시간이 초과"),
        (httpx.ConnectError("refused"), "연결할 수 없"),
    ],
)
def test_network_errors_are_translated(error, text):
    def handler(request):
        raise error

    with make_client(handler) as c:
        with pytest.raises(NotionError, match=text):
            c.me()


def test_retries_on_429_then_succeeds(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return reply({"code": "rate_limited"}, 429, {"Retry-After": "2"})
        return reply({"object": "user"})

    with make_client(handler) as c:
        assert c.me() == {"object": "user"}

    assert len(calls) == 3
    assert sleeps == [2.0, 2.0]


def test_gives_up_after_three_attempts_on_429(sleeps):
    calls = []

    def handler(request):
        calls.append(1)
        return reply({"code": "rate_limited"}, 429, {"Retry-After": "1"})

    with make_client(handler) as c:
        with pytest.raises(NotionError, match="너무 많"):
            c.me()

    assert len(calls) == 3
    assert len(sleeps) == 2


@pytest.mark.parametrize(
    "header, expected",
    [({"Retry-After": "100"}, 10.0), ({"Retry-After": "abc"}, 1.0), ({}, 1.0)],
)
def test_retry_after_is_capped_and_defaulted(sleeps, header, expected):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return reply({"code": "rate_limited"}, 429, header)
        return reply({"object": "user"})

    with make_client(handler) as c:
        c.me()

    assert sleeps == [expected]


def test_create_page_sends_parent_title_and_empty_children():
    seen = {}

    def handler(request):
        seen.update(body_of(request))
        return reply({"id": "p1"})

    with make_client(handler) as c:
        c.create_page("parent-1", "운영체제")

    assert seen["parent"] == {"page_id": "parent-1"}
    assert seen["properties"]["title"]["title"][0]["text"]["content"] == "운영체제"
    assert seen["children"] == []


def test_create_page_sends_blocks_in_batches_of_100():
    log = []

    def handler(request):
        log.append((request.method, request.url.path, len(body_of(request).get("children", []))))
        if request.url.path == "/v1/pages":
            return reply({"id": "p1"})
        return reply({"results": []})

    with make_client(handler) as c:
        page = c.create_page("parent", "제목", [paragraph(f"문단 {i}") for i in range(250)])

    assert page["id"] == "p1"
    assert log == [
        ("POST", "/v1/pages", 100),
        ("PATCH", "/v1/blocks/p1/children", 100),
        ("PATCH", "/v1/blocks/p1/children", 50),
    ]


def test_create_page_archives_half_built_page_on_failure():
    log = []

    def handler(request):
        log.append((request.method, request.url.path, body_of(request)))
        if request.url.path == "/v1/pages":
            return reply({"id": "p1"})
        if request.url.path == "/v1/blocks/p1/children":
            return reply({"code": "internal_server_error"}, 500)
        return reply({"id": "p1"})

    with make_client(handler) as c:
        with pytest.raises(NotionError, match="서버 오류"):
            c.create_page("parent", "제목", [paragraph("a")] * 101)

    assert ("PATCH", "/v1/pages/p1", {"archived": True}) in log


def test_original_error_is_raised_even_if_archiving_fails():
    def handler(request):
        if request.url.path == "/v1/pages" and request.method == "POST":
            return reply({"id": "p1"})
        return reply({"code": "internal_server_error"}, 500)

    with make_client(handler) as c:
        with pytest.raises(NotionError, match="서버 오류"):
            c.create_page("parent", "제목", [paragraph("a")] * 101)


@pytest.mark.parametrize(
    "page, is_none",
    [
        ({"id": "p", "archived": True}, True),
        ({"id": "p", "in_trash": True}, True),
        ({"id": "p", "archived": False, "in_trash": False}, False),
    ],
)
def test_find_page_ignores_trashed_pages(page, is_none):
    with make_client(lambda r: reply(page)) as c:
        assert (c.find_page("p") is None) is is_none
        assert c.page_exists("p") is (not is_none)


def test_find_page_returns_none_on_404_but_raises_on_401():
    with make_client(lambda r: reply({"code": "object_not_found"}, 404)) as c:
        assert c.find_page("p") is None

    with make_client(lambda r: reply({"code": "unauthorized"}, 401)) as c:
        with pytest.raises(NotionAuthError):
            c.find_page("p")


def search_page(page_id, title, parent_id=None, **extra):
    return {
        "id": page_id,
        "url": f"https://notion.so/{page_id}",
        "parent": (
            {"type": "page_id", "page_id": parent_id}
            if parent_id
            else {"type": "workspace"}
        ),
        "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}},
        **extra,
    }


def test_search_pages_paginates_skips_trashed_and_names_untitled():
    bodies = []

    def handler(request):
        body = body_of(request)
        bodies.append(body)
        if body.get("start_cursor") == "c2":
            return reply({"results": [search_page("c", "")], "has_more": False})
        return reply(
            {
                "results": [search_page("a", "첫째"), search_page("b", "지움", archived=True)],
                "has_more": True,
                "next_cursor": "c2",
            }
        )

    with make_client(handler) as c:
        pages = c.search_pages("운영")

    assert pages == [
        {"id": "a", "title": "첫째", "url": "https://notion.so/a", "parent_page_id": None},
        {"id": "c", "title": "(제목 없음)", "url": "https://notion.so/c", "parent_page_id": None},
    ]
    assert bodies[0]["query"] == "운영"
    assert bodies[0]["filter"] == {"property": "object", "value": "page"}
    assert bodies[1]["start_cursor"] == "c2"


def test_search_pages_omits_empty_query_and_respects_limit():
    seen = {}

    def handler(request):
        seen.update(body_of(request))
        return reply({"results": [search_page(str(i), f"p{i}") for i in range(3)], "has_more": False})

    with make_client(handler) as c:
        pages = c.search_pages("", limit=2)

    assert len(pages) == 2
    assert "query" not in seen


def test_search_pages_fetches_missing_ancestors_once():
    requests = []

    def handler(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/v1/search":
            return reply({
                "results": [search_page("leaf", "Leaf", parent_id="middle")],
                "has_more": False,
            })
        if request.url.path == "/v1/pages/middle":
            return reply(search_page("middle", "Middle", parent_id="root"))
        if request.url.path == "/v1/pages/root":
            return reply(search_page("root", "Root"))
        return reply({"code": "object_not_found"}, 404)

    with make_client(handler) as c:
        pages = c.search_pages("Leaf")

    assert pages == [
        {"id": "leaf", "title": "Leaf", "url": "https://notion.so/leaf", "parent_page_id": "middle"},
        {"id": "middle", "title": "Middle", "url": "https://notion.so/middle", "parent_page_id": "root"},
        {"id": "root", "title": "Root", "url": "https://notion.so/root", "parent_page_id": None},
    ]
    assert requests == [
        ("POST", "/v1/search"),
        ("GET", "/v1/pages/middle"),
        ("GET", "/v1/pages/root"),
    ]


def test_clear_children_lists_everything_before_deleting():
    log = []

    def handler(request):
        log.append((request.method, request.url.path))
        if request.method == "GET":
            if request.url.params.get("start_cursor") == "next":
                return reply({"results": [{"id": "b3"}], "has_more": False})
            return reply({"results": [{"id": "b1"}, {"id": "b2"}], "has_more": True, "next_cursor": "next"})
        return reply({"id": "x"})

    with make_client(handler) as c:
        c.clear_children("page-1")

    assert [m for m, _ in log] == ["GET", "GET", "DELETE", "DELETE", "DELETE"]
    assert [p for m, p in log if m == "DELETE"] == [
        "/v1/blocks/b1", "/v1/blocks/b2", "/v1/blocks/b3",
    ]


def test_append_blocks_batches_by_100():
    sizes = []

    def handler(request):
        sizes.append(len(body_of(request)["children"]))
        return reply({"results": []})

    with make_client(handler) as c:
        c.append_blocks("page-1", [paragraph("a")] * 150)

    assert sizes == [100, 50]


def test_update_title_and_archive_send_expected_bodies():
    log = []

    def handler(request):
        log.append((request.method, request.url.path, body_of(request)))
        return reply({"id": "p1"})

    with make_client(handler) as c:
        c.update_title("p1", "새 제목")
        c.archive_page("p1")

    assert log[0][:2] == ("PATCH", "/v1/pages/p1")
    assert log[0][2]["properties"]["title"]["title"][0]["text"]["content"] == "새 제목"
    assert log[1] == ("PATCH", "/v1/pages/p1", {"archived": True})