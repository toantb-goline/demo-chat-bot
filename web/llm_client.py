"""Thin wrapper around the Anthropic SDK with Vietnamese error messages."""

from __future__ import annotations

import functools
import logging
import re
from collections.abc import Iterator

import anthropic

from config import PROMPTS_DIR, get_settings

logger = logging.getLogger("tutor.llm")

REFUSAL_MESSAGE_VI = "AI từ chối xử lý nội dung này. Hãy thử lại với nội dung khác."


class LLMError(Exception):
    """Error with a user-facing Vietnamese message. Details go to the log only."""

    def __init__(self, message_vi: str):
        super().__init__(message_vi)
        self.message_vi = message_vi


@functools.lru_cache(maxsize=1)
def get_client() -> anthropic.Anthropic:
    settings = get_settings()
    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


@functools.lru_cache(maxsize=None)
def load_prompt(name: str) -> str:
    """Read web/prompts/<name>.md."""
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def map_error(exc: Exception, model: str) -> LLMError:
    """Convert an SDK exception into an LLMError with a Vietnamese message."""
    if isinstance(exc, LLMError):
        return exc
    if isinstance(exc, anthropic.AuthenticationError):
        msg = "API key không hợp lệ. Kiểm tra biến `ANTHROPIC_API_KEY`."
    elif isinstance(exc, anthropic.PermissionDeniedError):
        msg = "API key không có quyền dùng model này."
    elif isinstance(exc, anthropic.NotFoundError):
        msg = f"Không tìm thấy model `{model}`. Kiểm tra biến `MODEL`."
    elif isinstance(exc, anthropic.RateLimitError):
        msg = "Hệ thống đang quá tải hoặc đã hết hạn mức. Thử lại sau ít phút."
    elif isinstance(exc, anthropic.APIConnectionError):  # includes APITimeoutError
        msg = "Không kết nối được tới Anthropic API. Kiểm tra mạng."
    elif isinstance(exc, anthropic.BadRequestError) and "credit balance" in str(exc).lower():
        msg = "Tài khoản Anthropic đã hết credit. Nạp thêm trên Anthropic Console."
    elif isinstance(exc, anthropic.APIStatusError):
        msg = f"Máy chủ AI gặp lỗi (mã {exc.status_code}). Thử lại sau."
    else:
        msg = "Có lỗi không mong muốn khi gọi AI. Thử lại sau."
    logger.error("LLM call failed (%s): %s", type(exc).__name__, exc)
    return LLMError(msg)


def describe_messages(messages: list[dict]) -> str:
    """One-line payload summary for the log, without any base64 data."""
    parts = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            kinds = [f"text({len(content)})"]
        else:
            kinds = []
            for block in content:
                t = block.get("type")
                if t == "text":
                    kinds.append(f"text({len(block['text'])})")
                else:
                    size_kb = len(block.get("source", {}).get("data", "")) // 1024
                    kinds.append(f"{t}({size_kb}KB)")
        parts.append(f"{m['role']}[{', '.join(kinds)}]")
    return " ".join(parts)


def _request_kwargs(system: str, messages: list[dict], max_tokens: int, model: str | None) -> dict:
    settings = get_settings()
    kwargs = {
        "model": model or settings.model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
    }
    if settings.effort:
        kwargs["output_config"] = {"effort": settings.effort}
    logger.info("Calling %s: %s", kwargs["model"], describe_messages(messages))
    return kwargs


def complete(system: str, messages: list, max_tokens: int, model: str | None = None) -> str:
    """Single non-streaming call. Returns the concatenated text blocks."""
    kwargs = _request_kwargs(system, messages, max_tokens, model)
    try:
        response = get_client().messages.create(**kwargs)
    except Exception as exc:
        raise map_error(exc, kwargs["model"]) from exc
    logger.info(
        "Response stop_reason=%s input_tokens=%s output_tokens=%s",
        response.stop_reason,
        response.usage.input_tokens,
        response.usage.output_tokens,
    )
    if response.stop_reason == "refusal":
        raise LLMError(REFUSAL_MESSAGE_VI)
    if response.stop_reason == "max_tokens":
        logger.warning("Response truncated by max_tokens=%s", max_tokens)
    return "".join(block.text for block in response.content if block.type == "text")


def stream(system: str, messages: list, max_tokens: int, model: str | None = None) -> Iterator[str]:
    """Yield text chunks as they arrive (for st.write_stream)."""
    if get_settings().mock_llm:
        import mock_llm

        last = messages[-1]["content"]
        texts = [last] if isinstance(last, str) else [b["text"] for b in last if b.get("type") == "text"]
        question = re.sub(r"<settings>.*?</settings>\s*", "", texts[-1] if texts else "", flags=re.S)
        yield from mock_llm.chat_reply(question)
        return
    kwargs = _request_kwargs(system, messages, max_tokens, model)
    try:
        with get_client().messages.stream(**kwargs) as s:
            yield from s.text_stream
            final = s.get_final_message()
    except Exception as exc:
        raise map_error(exc, kwargs["model"]) from exc
    logger.info(
        "Stream done stop_reason=%s input_tokens=%s output_tokens=%s",
        final.stop_reason,
        final.usage.input_tokens,
        final.usage.output_tokens,
    )
    if final.stop_reason == "refusal":
        yield f"\n\n_{REFUSAL_MESSAGE_VI}_"
    elif final.stop_reason == "max_tokens":
        yield "\n\n_(Câu trả lời bị cắt vì quá dài. Hãy hỏi tiếp để xem phần còn lại.)_"
