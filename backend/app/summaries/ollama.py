import json
import logging

import httpx

from app.core import config

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """사용자에게 그대로 보여줄 수 있는 AI 처리 실패 사유"""


def chat_json(system: str, user: str) -> dict:
    content = ""

    try:
        res = httpx.post(
            f"{config.OLLAMA_BASE_URL}/api/chat",
            json={
                "model": config.OLLAMA_MODEL,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {
                    "temperature": 0.2,
                    "num_ctx": 8192,
                    "num_predict": 6000,
                },
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=config.OLLAMA_TIMEOUT,
        )
        res.raise_for_status()

        data = res.json()
        message = data.get("message", {})
        content = message.get("content", "")
        done_reason = data.get("done_reason", "")

        logger.info(
            "Ollama response: done=%s, done_reason=%s, "
            "prompt_eval_count=%s, eval_count=%s, content_length=%d",
            data.get("done"),
            done_reason,
            data.get("prompt_eval_count"),
            data.get("eval_count"),
            len(content),
        )

        if not content.strip():
            logger.warning(
                "Ollama returned empty content. done_reason=%s",
                done_reason,
            )
            raise LLMError(
                "AI가 빈 응답을 반환했습니다. 다시 시도해 주세요."
            )

        if done_reason == "length":
            logger.warning(
                "Ollama response reached token limit. content_length=%d",
                len(content),
            )
            raise LLMError(
                "AI 응답이 길이 제한에 도달했습니다. "
                "입력 내용을 줄여 다시 시도해 주세요."
            )
        
        result = json.loads(content)

        if not isinstance(result, dict):
            raise LLMError("AI 응답 형식이 올바르지 않습니다.")

        return result
        
    except httpx.ConnectError as e:
        raise LLMError(
            "AI 서버(Ollama)에 연결할 수 없습니다."
        ) from e
    except httpx.TimeoutException as e:
        raise LLMError(
            "AI 응답 시간이 초과되었습니다."
        ) from e
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise LLMError(
                f"모델 {config.OLLAMA_MODEL}이(가) 설치되지 않았습니다."
            ) from e
        raise LLMError(
            f"AI 서버 오류 ({e.response.status_code})"
        ) from e

    except json.JSONDecodeError as e:
        logger.warning(
            "Ollama returned invalid JSON. position=%d, error=%s, response_end=%r",
            e.pos,
            e.msg,
            content[-500:],
        )
        raise LLMError(
            "AI 응답을 해석하지 못했습니다. 다시 시도해 주세요."
        ) from e