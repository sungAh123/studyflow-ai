import pytest

from app.notion.blocks import (
    RICH_TEXT_LIMIT,
    build_note_blocks,
    note_title,
    rich_text,
    split_text,
    code_blocks,
)


def test_short_text_is_one_part():
    assert split_text("짧은 글") == ["짧은 글"]


def test_empty_text_makes_no_parts():
    assert split_text("") == []
    assert split_text("  \n ") == []


def test_exactly_limit_is_not_split():
    assert split_text("가" * 2000) == ["가" * 2000]


def test_long_text_loses_nothing():
    parts = split_text("가" * 4500)

    assert [len(p) for p in parts] == [2000, 2000, 500]
    assert "".join(parts) == "가" * 4500


def test_prefers_newline_as_cut_point():
    text = "가" * 1500 + "\n" + "나" * 1000

    assert split_text(text) == ["가" * 1500, "나" * 1000]


def test_prefers_space_when_no_newline():
    text = "가" * 1500 + " " + "나" * 1000

    assert split_text(text) == ["가" * 1500, "나" * 1000]


def test_ignores_cut_point_that_is_too_early():
    # 줄바꿈이 앞쪽에만 있으면 거기서 자르지 않고 limit에서 자른다.
    parts = split_text("가" * 10 + "\n" + "나" * 3000)

    assert len(parts[0]) == 2000
    assert all(len(p) <= RICH_TEXT_LIMIT for p in parts)


def test_realistic_text_stays_under_limit_and_keeps_content():
    text = " ".join(f"문장 {i}번입니다." for i in range(1000))

    parts = split_text(text)

    assert all(len(p) <= RICH_TEXT_LIMIT for p in parts)
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")


def test_rich_text_splits_and_marks_bold():
    items = rich_text("가" * 4500, bold=True)

    assert [len(i["text"]["content"]) for i in items] == [2000, 2000, 500]
    assert all(i["annotations"] == {"bold": True} for i in items)
    assert "annotations" not in rich_text("글")[0]


def test_build_note_blocks_structure():
    blocks = build_note_blocks(
        "전체 요약 문장",
        [{"title": "프로세스", "points": ["핵심 1", "핵심 2"]}],
        [{"term": "PCB", "definition": "프로세스 제어 블록"}],
    )

    assert [b["type"] for b in blocks] == [
        "heading_2", "paragraph",
        "heading_2", "heading_3", "bulleted_list_item", "bulleted_list_item",
        "heading_2", "bulleted_list_item",
    ]
    assert all(b["object"] == "block" for b in blocks)
    term = blocks[-1]["bulleted_list_item"]["rich_text"]
    assert term[0]["text"]["content"] == "PCB"
    assert term[0]["annotations"] == {"bold": True}
    assert term[1]["text"]["content"] == ": 프로세스 제어 블록"


def test_build_note_blocks_omits_empty_parts():
    assert build_note_blocks("  ", [], []) == []

    blocks = build_note_blocks("요약", [], [])
    assert [b["type"] for b in blocks] == ["heading_2", "paragraph"]


def test_blank_points_are_skipped_and_missing_title_gets_default():
    blocks = build_note_blocks("요약", [{"points": ["", "  ", "핵심"]}], [])

    types = [b["type"] for b in blocks]
    assert types == ["heading_2", "paragraph", "heading_2", "heading_3", "bulleted_list_item"]
    assert blocks[3]["heading_3"]["rich_text"][0]["text"]["content"] == "(제목 없음)"


@pytest.mark.parametrize(
    "filename, expected",
    [
        ("1주차 강의 자료.pdf", "1주차 강의 자료"),
        ("a.b.pdf", "a.b"),
        ("", "제목 없음"),
        ("가" * 200 + ".pdf", "가" * 100),
    ],
)
def test_note_title(filename, expected):
    assert note_title(filename) == expected


def test_table_original_is_appended_as_code_blocks():
    blocks = build_note_blocks("요약", [], [], [(1, "가" * 4500)])
    types = [b["type"] for b in blocks]
    assert types == ["heading_2", "paragraph", "heading_2", "paragraph", "code", "code", "code"]

def test_no_tables_means_no_table_section():
    assert all(b["type"] != "code" for b in build_note_blocks("요약", [], [], []))