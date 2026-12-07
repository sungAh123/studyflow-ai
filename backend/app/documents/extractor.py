import re
import subprocess

from app.core.config import EXTRACT_TIMEOUT, MAX_PAGES, MIN_TEXT_CHARS

TABLE_LINE = re.compile(r"\S(?: {2,}\S){2,}")  # 공백 2칸 이상으로 끊긴 칸이 3개 이상
TABLE_RATIO = 0.3  # 비어 있지 않은 줄 중 표 줄 비율이 이 이상이면 표 쪽으로 본다
NUMBER = re.compile(r"\d")

TIMEOUT_MESSAGE = (
    "추출 시간이 너무 오래 걸려 중단했습니다. "
    "PDF를 다른 프로그램으로 다시 저장(인쇄 → PDF로 저장)해서 올려 보세요."
)
UNREADABLE_MESSAGE = "PDF를 읽을 수 없습니다. 손상된 파일일 수 있습니다."


class ExtractionError(Exception):
    """사용자에게 그대로 보여줄 수 있는 추출 실패 사유"""


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=EXTRACT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ExtractionError(TIMEOUT_MESSAGE)
    except FileNotFoundError:
        raise ExtractionError("서버에 PDF 추출 도구(poppler)가 설치되어 있지 않습니다.")

        
def _check_pdf(path: str) -> None:
    """쪽 수 제한과 암호 여부를 추출 전에 확인"""
    res = _run(["pdfinfo", path])
    err = res.stderr.decode("utf-8", "replace").lower()
    if "incorrect password" in err or "encrypted" in err:
        raise ExtractionError("암호가 걸린 PDF는 지원하지 않습니다.")
    if res.returncode != 0:
        raise ExtractionError(UNREADABLE_MESSAGE)

    match = re.search(r"^Pages:\s+(\d+)", res.stdout.decode("utf-8", "replace"), re.M)
    if match and int(match.group(1)) > MAX_PAGES:
        raise ExtractionError(f"{MAX_PAGES}쪽을 초과하는 PDF는 지원하지 않습니다.")


def _split_pages(raw: bytes) -> list[str]:
    pages = [p for p in raw.decode("utf-8", "replace").split("\f")]
    if pages and not pages[-1].strip():
        pages.pop()     # 마지막 쪽 뒤의 구분자가 만드는 빈 항목
    return pages 


def _looks_like_table(layout_page: str) -> bool:
    lines = [ln.strip() for ln in layout_page.splitlines() if ln.strip()]
    if not lines:
        return False
    table_lines = [ln for ln in lines if TABLE_LINE.search(ln)]
    numeric = [ln for ln in table_lines if NUMBER.search(ln)]
    # 표 줄이 충분히 많거나, 숫자가 든 표 줄이 2줄 이상이면 표로 본다
    return len(table_lines) / len(lines) >= TABLE_RATIO or len(numeric) >= 2


def extract_pages(path: str) -> tuple[list[str], list[int]]:
    """쪽별 테스트와, 표로 판별되어 레이아웃 결과를 쓴 쪽 번호(1부터)를 돌려준다."""
    _check_pdf(path)

    plain = _run(["pdftotext", "-enc", "UTF-8", path, "-"])
    layout = _run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"])
    if plain.returncode != 0 or layout.returncode != 0:
        raise ExtractionError(UNREADABLE_MESSAGE)

    plain_pages = _split_pages(plain.stdout)
    layout_pages = _split_pages(layout.stdout)

    pages: list[str] = []
    table_pages: list[int] = []
    for i, text in enumerate(plain_pages):
        if i < len(layout_pages) and _looks_like_table(layout_pages[i]):
            # 표는 열 위치가 중요하므로 레이아웃 결과를 쓰되, 불필요한 공백은 줄인다
            text = re.sub(r" {3,}", "  ", layout_pages[i])
            table_pages.append(text.strip())
        pages.append(text.strip())
    
    if sum(len(p) for p in pages) < MIN_TEXT_CHARS:
        raise ExtractionError("텍스트를 추출할 수 없습니다. 스캔본 PDF는 지원하지 않습니다.")
    return pages, table_pages