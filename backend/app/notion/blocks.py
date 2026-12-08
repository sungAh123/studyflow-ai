from pathlib import Path

RICH_TEXT_LIMIT = 2000      # 텍스트 조각 하나의 최대 글자 수
RICH_TEXT_MAX_ITEMS = 100   # 블록 하나의 텍스트 조각 최대 개수
BLOCKS_PER_REQUEST = 100    # 요청 한 번에 보낼 수 있는 블록 수
TITLE_LIMIT = 100
WARNING_TEXT = "AI가 정리한 노트입니다. 숫자와 표는 반드시 원문과 확인하세요."
TOGGLE_CHILD_LIMIT = 100    # 토글 하나에 넣을 수 있는 자식 수
REQUEST_BLOCK_BUDGET = 300  # 한 요청에 보내는 전체 블록 수(자식 포함) 상한
TABLE_ROW_LIMIT = 99  # 머리글 행을 더해 표 하나가 100행 이하가 되도록


def split_text(text: str, limit: int = RICH_TEXT_LIMIT) -> list[str]:
    """limit 글자 이하로 자른다. 가능하면 줄바꿈, 다음으로 공백 위치에서 자른다."""
    text = text.strip()
    parts: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


def rich_text(text: str, bold: bool = False) -> list[dict]:
    items = []
    for part in split_text(text):
        item: dict = {"type": "text", "text": {"content": part}}
        if bold:
            item["annotations"] = {"bold": True}
        items.append(item)
    return items


def _block(kind: str, rich: list[dict]) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": rich[:RICH_TEXT_MAX_ITEMS]}}


def heading(text: str, level: int = 2) -> dict:
    return _block(f"heading_{level}", rich_text(text))


def paragraph(text: str) -> dict:
    return _block("paragraph", rich_text(text))


def bullet(text: str) -> dict:
    return _block("bulleted_list_item", rich_text(text)) 


def callout(text: str, emoji: str, color: str = "gray_background") -> dict:
    block = _block("callout", rich_text(text))
    block["callout"]["icon"] = {"type": "emoji", "emoji": emoji}
    block["callout"]["color"] = color
    return block


def divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}


def table_of_contents() -> dict:
    return {"object": "block", "type": "table_of_contents", "table_of_contents": {}}


def toggle(title: str, children: list[dict]) -> dict:
    block = _block("toggle", rich_text(title))
    if children:
        block["toggle"]["children"] = children
    return block


def section_toggles(title: str, points: list[str]) -> list[dict]:
    """소주제 하나를 토글로 만든다. 항목이 100개를 넘으면 토글을 나눈다."""
    points = [p for p in points if p.strip()]
    groups = [
        points[i:i + TOGGLE_CHILD_LIMIT] for i in range(0, len(points), TOGGLE_CHILD_LIMIT)
    ] or [[]]
    return [
        toggle(title if n == 1 else f"{title} ({n})", [bullet(p) for p in group])
        for n, group in enumerate(groups, start=1)
    ]


def note_title(filename: str) -> str:
    """파일명에서 확장자를 뗀 학습 노트 제목"""
    title = Path(filename).stem.strip()[:TITLE_LIMIT]
    return title or "제목 없음"


def code_blocks(text: str) -> list[dict]:
    """원문을 code 블록으로. 2000자 제한 때문에 나누어 여러 블록으로 만든다."""
    return [
        {
            "object": "block",
            "type": "code",
            "code": {
                "language": "plain text",
                "rich_text": [{"type": "text", "text": {"content": part}}],
            },
        }
        for part in split_text(text)
    ]


def count_blocks(block: dict) -> int:
    children = block[block["type"]].get("children", [])
    return 1 + sum(count_blocks(c) for c in children)


def batch_blocks(
    blocks: list[dict],
    max_top: int = BLOCKS_PER_REQUEST,
    budget: int = REQUEST_BLOCK_BUDGET,
) -> list[list[dict]]:
    """최상위 블록을 요청 단위로 묶음. 자식이 딸린 블록은 쪼개지 않는다."""
    batches: list[list[dict]] = []
    current: list[dict] = []
    total = 0
    for block in blocks:
        size = count_blocks(block)
        if current and (len(current) >= max_top or total + size > budget):
            batches.append(current)
            current, total = [], 0
        current.append(block)
        total += size
    if current:
        batches.append(current)
    return batches


def _join_with_dividers(parts: list[list[dict]]) -> list[dict]:
    blocks: list[dict] = []
    for i, part in enumerate(parts):
        if i:
            blocks.append(divider())
        blocks.extend(part)
    return blocks


def build_note_blocks(
    overview: str, 
    sections: list[dict],
    terms: list[dict], 
    tables: list[tuple[int, str]] | None = None
) -> list[dict]:
    """요약 결과를 Notion 블록 목록으로 바꿈. 영역 사이에는 구분선이 들어감"""
    parts: list[list[dict]] = [
        [callout(WARNING_TEXT, "⚠️", "yellow_background"), table_of_contents()]
    ]

    if overview.strip():
        parts.append([callout(overview, "💡", "blue_background")])
    
    if sections:
        part = [heading("📚 목차별 핵심 내용", level=1)]

        for index, section in enumerate(sections, start=1):
            title = section.get("title", "").strip() or "(제목 없음)"
            numbered_title = f"{index:02d}. {title}"

            part.extend(
                section_toggles(numbered_title, section.get("points", []))
            )

        parts.append(part)

    pairs = [
        (item.get("term", "").strip(), item.get("definition", "").strip())
        for item in terms  
    ]
    pairs = [(term, definition) for term, definition in pairs if term]
    if pairs: 
        parts.append([
            heading("📖 주요 용어", level=1),
            *term_table(pairs)
        ])

    todos = review_todos(sections)
    if todos:
        parts.append([
            heading("✅ 복습 체크리스트", level=1),
            *todos
        ])

    if tables:
        part = [heading("📄 원문 표", level=1)]
        for no, text in tables:
            part.append(paragraph(f"{no}쪽"))
            part.extend(code_blocks(text))
        parts.append(part)

    return _join_with_dividers(parts)


def _row(cells: list[list[dict]]) -> dict:
    return {
        "object": "block",
        "type": "table_row",
        "table_row": {"cells": [c[:RICH_TEXT_MAX_ITEMS] for c in cells]},
    }



def deduplicate_terms(
    terms: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """중복되거나 내용이 없는 용어를 제거한다."""
    result = []
    seen: set[str] = set()

    for term, definition in terms:
        term = (term or "").strip()
        definition = (definition or "").strip()

        if not term or not definition:
            continue

        key = term.casefold()

        if key in seen:
            continue

        seen.add(key)
        result.append((term, definition))

    return result



def term_table(terms: list[tuple[str, str]]) -> list[dict]:
    """(용어, 설명) 목록을 2열 표로 변환한다.
    99개를 넘으면 표를 여러 개로 나눈다.
    """
    terms = deduplicate_terms(terms)

    tables = []

    for i in range(0, len(terms), TABLE_ROW_LIMIT):
        rows = [
            _row([
                rich_text("용어", bold=True),
                rich_text("설명", bold=True),
            ])
        ]

        for term, definition in terms[i:i + TABLE_ROW_LIMIT]:
            rows.append(
                _row([
                    rich_text(term, bold=True),
                    rich_text(definition),
                ])
            )

        tables.append(
            {
                "object": "block",
                "type": "table",
                "table": {
                    "table_width": 2,
                    "has_column_header": True,
                    "has_row_header": False,
                    "children": rows,
                },
            }
        )

    return tables



def review_todos(sections: list[dict]) -> list[dict]:
    """소주제 제목을 체크박스로 변환한다. 중복과 빈 제목은 제외한다."""
    seen: set[str] = set()
    blocks = []

    for section in sections:
        title = (section.get("title") or "").strip()
        key = title.casefold()

        if not title or key in seen:
            continue

        seen.add(key)

        block = _block("to_do", rich_text(title))
        block["to_do"]["checked"] = False
        blocks.append(block)

    return blocks
