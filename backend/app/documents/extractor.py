import re
import subprocess

from app.core.config import EXTRACT_TIMEOUT, MAX_PAGES, MIN_TEXT_CHARS


class ExtractionError(Exception):
    """사용자에게 그대로 보여줄 수 있는 추출 실패 사유"""


TIMEOUT_MESSAGE = (
    "추출 시간이 너무 오래 걸려 중단했습니다. "
    "PDF를 다른 프로그램으로 다시 저장(인쇄 → PDF로 저장)해서 올려 보세요."
)
UNREADABLE_MESSAGE = "PDF를 읽을 수 없습니다. 손상된 파일일 수 있습니다."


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


def extract_pages(path: str) -> list[str]:
    _check_pdf(path)

    res = _run(["pdftotext", "-enc", "UTF-8", path, "-"])
    if res.returncode != 0:
        raise ExtractionError(UNREADABLE_MESSAGE)

    # pdftotext는 쪽 사이에 폼 피드(\f)를 넣는다. 마지막 쪽 뒤의 빈 항목은 버린다.
    pages = [p.strip() for p in res.stdout.decode("utf-8", "replace").split("\f")]
    if pages and not pages[-1]:
        pages.pop()

    if sum(len(p) for p in pages) < MIN_TEXT_CHARS:
        raise ExtractionError("텍스트를 추출할 수 없습니다. 스캔본 PDF는 지원하지 않습니다.")
    return pages