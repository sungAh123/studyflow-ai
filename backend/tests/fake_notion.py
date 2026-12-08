import itertools
import json

import httpx

BLOCK_LIMIT = 100   # 요청 한 번에 보낼 수 있는 블록 수
TEXT_LIMIT = 2000   # 텍스트 조각 하나의 최대 글자 수
MAX_DEPTH = 2             # 한 요청 안에서 허용하는 중첩 단계
TOTAL_BLOCK_LIMIT = 1000  # 한 요청의 전체 블록 수(자식 포함)


class FakeNotion:
    """Notion API를 메모리에서 흉내 낸다. 실제 제한(블록 100개, 텍스트 2000자)을 검사한다.
    archive()는 해당 페이지만 삭제 처리하고 하위 페이지로 전파하지 않는다."""

    def __init__(self):
        self.pages: dict[str, dict] = {}
        self.blocks: dict[str, list[dict]] = {}
        self.requests: list[tuple[str, str]] = []
        self.tokens_seen: list[str] = []
        self.token_valid = True
        self._ids = itertools.count(1)
        self._fail_rules: list[dict] = []

    # ---- 테스트에서 쓰는 도우미 ----

    def add_page(self, title: str, parent_id: str | None = None) -> str:
        page_id = f"page-{next(self._ids)}"
        self.pages[page_id] = {
            "id": page_id,
            "url": f"https://notion.so/{page_id}",
            "archived": False,
            "parent_id": parent_id,
            "title": title,
        }
        self.blocks[page_id] = []
        return page_id

    def archive(self, page_id: str) -> None:
        """사용자가 Notion에서 페이지를 지운 상황."""
        self.pages[page_id]["archived"] = True

    def fail(self, method: str, path: str, status: int = 500, after: int = 0) -> None:
        """method와 path가 같은 요청 중 after번을 넘긴 다음 요청 한 번을 실패시킨다."""
        self._fail_rules.append(
            {"method": method, "path": path, "status": status, "after": after}
        )

    def title(self, page_id: str) -> str:
        return self.pages[page_id]["title"]

    def parent_of(self, page_id: str) -> str | None:
        return self.pages[page_id]["parent_id"]

    def is_alive(self, page_id: str) -> bool:
        return page_id in self.pages and not self.pages[page_id]["archived"]

    def alive_pages(self) -> list[str]:
        return [pid for pid in self.pages if self.is_alive(pid)]

    def children_pages(self, parent_id: str) -> list[str]:
        return [
            pid for pid, p in self.pages.items()
            if p["parent_id"] == parent_id and not p["archived"]
        ]

    def block_types(self, page_id: str) -> list[str]:
        return [b["type"] for b in self.blocks[page_id]]

    @staticmethod
    def _children_of(block: dict) -> list[dict]:
        return block[block["type"]].get("children", [])

    def _flatten(self, blocks: list[dict]):
        for block in blocks:
            yield block
            yield from self._flatten(self._children_of(block))

    @staticmethod
    def _text_of(block: dict) -> str | None:
        kind = block["type"]
        data = block[kind]
        if kind == "table_row":
            return " | ".join(
                "".join(i["text"]["content"] for i in cell) for cell in data["cells"]
            )
        if "rich_text" in data:
            return "".join(i["text"]["content"] for i in data["rich_text"])
        return None  # 구분선, 목차, 표 자체

    def block_texts(self, page_id: str) -> list[str]:
        """자식까지 깊이 우선으로 펼친 텍스트. 구분선·목차·표 자체는 빠진다."""
        texts = (self._text_of(b) for b in self._flatten(self.blocks[page_id]))
        return [t for t in texts if t is not None]

    def _count(self, blocks: list[dict]) -> int:
        return sum(1 + self._count(self._children_of(b)) for b in blocks)

    # ---- HTTP 처리 ----

    def handler(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        self.requests.append((method, path))

        if not self.token_valid:
            return self._error(401, "unauthorized", "API token is invalid.")
        failed_status = self._pop_failure(method, path)
        if failed_status is not None:
            return self._error(failed_status, "internal_server_error", "simulated failure")

        body = json.loads(request.content) if request.content else {}
        route = path.strip("/").split("/")[1:]  # "v1" 제거

        if route == ["users", "me"] and method == "GET":
            return self._ok({"object": "user", "type": "bot"})
        if route == ["search"] and method == "POST":
            return self._search(body)
        if route == ["pages"] and method == "POST":
            return self._create_page(body)
        if len(route) == 2 and route[0] == "pages":
            return self._page(method, route[1], body)
        if len(route) == 3 and route[0] == "blocks" and route[2] == "children":
            return self._children(method, route[1], body)
        if len(route) == 2 and route[0] == "blocks" and method == "DELETE":
            return self._delete_block(route[1])
        # 알 수 없는 경로는 404가 아니라 400으로 돌려 테스트가 조용히 통과하지 않게 한다.
        return self._error(400, "invalid_request_url", f"unknown route {method} {path}")

    def _pop_failure(self, method: str, path: str) -> int | None:
        for rule in self._fail_rules:
            if rule["method"] == method and rule["path"] == path:
                if rule["after"] > 0:
                    rule["after"] -= 1
                    return None
                self._fail_rules.remove(rule)
                return rule["status"]
        return None

    @staticmethod
    def _ok(data: dict) -> httpx.Response:
        return httpx.Response(200, json=data)

    @staticmethod
    def _error(status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(
            status,
            json={"object": "error", "status": status, "code": code, "message": message},
        )

    @staticmethod
    def _render(page: dict) -> dict:
        return {
            "object": "page",
            "id": page["id"],
            "url": page["url"],
            "archived": page["archived"],
            "in_trash": False,
            "parent": (
                {"type": "page_id", "page_id": page["parent_id"]}
                if page["parent_id"]
                else {"type": "workspace"}
            ),
            "properties": {
                "title": {"type": "title", "title": [{"plain_text": page["title"]}]}
            },
        }

    def _validate(self, blocks: list[dict], depth: int = 0) -> str | None:
        if len(blocks) > BLOCK_LIMIT:
            return f"children.length should be ≤ {BLOCK_LIMIT}, instead was {len(blocks)}."
        if depth == 0 and self._count(blocks) > TOTAL_BLOCK_LIMIT:
            return f"too many blocks in one request (> {TOTAL_BLOCK_LIMIT})."
        for block in blocks:
            kind = block["type"]
            data = block[kind]
            items = list(data.get("rich_text", []))
            for cell in data.get("cells", []):
                items.extend(cell)
            if any(len(i["text"]["content"]) > TEXT_LIMIT for i in items):
                return f"rich_text content length should be ≤ {TEXT_LIMIT}."
            children = self._children_of(block)
            if kind == "table" and (
                not children
                or any(len(r["table_row"]["cells"]) != data["table_width"] for r in children)
            ):
                return "table_width and table_row cells must match."
            if children:
                if depth >= MAX_DEPTH:
                    return "Exceeded the maximum nesting depth."
                problem = self._validate(children, depth + 1)
                if problem:
                    return problem
        return None

    def _add_blocks(self, parent_id: str, blocks: list[dict]) -> None:
        for block in blocks:
            self.blocks[parent_id].append({"id": f"block-{next(self._ids)}", **block})

    def _search(self, body: dict) -> httpx.Response:
        query = body.get("query", "")
        results = [
            self._render(p) for p in reversed(list(self.pages.values())) if query in p["title"]
        ]
        return self._ok({"results": results, "has_more": False, "next_cursor": None})

    def _create_page(self, body: dict) -> httpx.Response:
        parent_id = body["parent"]["page_id"]
        if parent_id not in self.pages:
            return self._error(404, "object_not_found", "parent not found")
        children = body.get("children", [])
        problem = self._validate(children)
        if problem:
            return self._error(400, "validation_error", problem)
        title = "".join(i["text"]["content"] for i in body["properties"]["title"]["title"])
        page_id = self.add_page(title, parent_id)
        self._add_blocks(page_id, children)
        return self._ok(self._render(self.pages[page_id]))

    def _page(self, method: str, page_id: str, body: dict) -> httpx.Response:
        page = self.pages.get(page_id)
        if page is None:
            return self._error(404, "object_not_found", "page not found")
        if method == "PATCH":
            if "archived" in body:
                page["archived"] = body["archived"]
            if "properties" in body:
                page["title"] = "".join(
                    i["text"]["content"] for i in body["properties"]["title"]["title"]
                )
        return self._ok(self._render(page))

    def _children(self, method: str, parent_id: str, body: dict) -> httpx.Response:
        if parent_id not in self.blocks:
            return self._error(404, "object_not_found", "block not found")
        if method == "PATCH":
            children = body.get("children", [])
            problem = self._validate(children)
            if problem:
                return self._error(400, "validation_error", problem)
            self._add_blocks(parent_id, children)
            return self._ok({"results": []})
        results = [{"id": b["id"]} for b in self.blocks[parent_id]]
        return self._ok({"results": results, "has_more": False, "next_cursor": None})

    def _delete_block(self, block_id: str) -> httpx.Response:
        for blocks in self.blocks.values():
            for block in blocks:
                if block["id"] == block_id:
                    blocks.remove(block)
                    return self._ok({"id": block_id})
        return self._error(404, "object_not_found", "block not found")