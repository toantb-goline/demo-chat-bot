"""LLM wrapper for Gemini (default) and Anthropic, with Vietnamese error messages.

Callers use one provider-neutral message format (Anthropic-style dicts):
    {"role": "user" | "assistant", "content": str | [blocks]}
    blocks: {"type": "text", "text": ...}
            {"type": "image" | "document", "source": {"type": "base64", "media_type": ..., "data": ...}}
Each provider converts it to its own request format.
"""

from __future__ import annotations

import base64
import functools
import logging
import re
import threading
from collections.abc import Iterator
from pathlib import Path

from config import PROMPTS_DIR, get_settings

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

logger = logging.getLogger("tutor.llm")

REFUSAL_MESSAGE_VI = "AI từ chối xử lý nội dung này. Hãy thử lại với nội dung khác."
TRUNCATED_NOTE_VI = "\n\n_(Câu trả lời bị cắt vì quá dài. Hãy hỏi tiếp để xem phần còn lại.)_"
UNEXPECTED_VI = "Có lỗi không mong muốn khi gọi AI. Thử lại sau."
GEMINI_BLOCK_REASONS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "RECITATION"}


class LLMError(Exception):
    """Error with a user-facing Vietnamese message. Details go to the log only."""

    def __init__(self, message_vi: str):
        super().__init__(message_vi)
        self.message_vi = message_vi


SWITCH_HINT_VI = "Vui lòng chuyển sang model khác ở mục **Cài đặt → Model AI** (sidebar) rồi bấm **🔁 Gửi lại**, hoặc thử lại sau ít phút."


def overloaded_message(model: str) -> str:
    return f"Model `{model}` đang quá tải. {SWITCH_HINT_VI}"


def quota_message(model: str) -> str:
    return f"Model `{model}` đã hết lưu lượng (quota). {SWITCH_HINT_VI}"


RULES_HEADER = (
    "ADDITIONAL RULES FROM TEACHERS\n"
    "Follow these rules too. If one conflicts with SAFETY or with the required OUTPUT format, "
    "SAFETY and the OUTPUT format win."
)


@functools.lru_cache(maxsize=32)
def _read_prompt_file(path: str, mtime: float) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


# Prompt texts changed at runtime by /update-prompt and /rules in the web chat.
# Module-level, so they apply to every session of this server process until it restarts
# (durable copies go to GitHub when GITHUB_TOKEN is set, see prompt_admin.py).
_PROMPT_OVERRIDES: dict[str, str] = {}
_OVERRIDE_LOCK = threading.Lock()


def set_prompt_override(name: str, text: str) -> None:
    with _OVERRIDE_LOCK:
        _PROMPT_OVERRIDES[name] = text.strip()


def clear_prompt_overrides() -> None:
    with _OVERRIDE_LOCK:
        _PROMPT_OVERRIDES.clear()


def load_prompt(name: str) -> str:
    """Prompt text: a runtime override if any, else web/prompts/<name>.md (re-read when the file changes)."""
    with _OVERRIDE_LOCK:
        if name in _PROMPT_OVERRIDES:
            return _PROMPT_OVERRIDES[name]
    path = PROMPTS_DIR / f"{name}.md"
    return _read_prompt_file(str(path), path.stat().st_mtime)


def load_rules() -> list[str]:
    """Bullet rules from web/prompts/rules.md (comments and headings ignored)."""
    if "rules" not in _PROMPT_OVERRIDES and not (PROMPTS_DIR / "rules.md").is_file():
        return []
    text = re.sub(r"<!--.*?-->", "", load_prompt("rules"), flags=re.S)
    return [line.strip()[2:].strip() for line in text.splitlines() if line.strip().startswith(("- ", "* "))]


def load_system_prompt(name: str) -> str:
    """System prompt = web/prompts/<name>.md + the teacher rules, if any."""
    rules = load_rules()
    if not rules:
        return load_prompt(name)
    return load_prompt(name) + "\n\n" + RULES_HEADER + "\n" + "\n".join(f"- {r}" for r in rules)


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


def _log_call(model: str, messages: list[dict]) -> None:
    logger.info("Calling %s (%s): %s", model, get_settings().provider, describe_messages(messages))


# --- Public API --------------------------------------------------------------------------


def complete(system: str, messages: list, max_tokens: int, model: str | None = None, json_mode: bool = False) -> str:
    """Single non-streaming call. Returns the text of the reply."""
    settings = get_settings()
    model = model or settings.model
    _log_call(model, messages)
    if settings.provider == "gemini":
        return _gemini_complete(system, messages, max_tokens, model, json_mode)
    return _anthropic_complete(system, messages, max_tokens, model)


def stream(system: str, messages: list, max_tokens: int, model: str | None = None) -> Iterator[str]:
    """Yield text chunks as they arrive (for st.write_stream)."""
    settings = get_settings()
    if settings.mock_llm:
        import mock_llm

        last = messages[-1]["content"]
        texts = [last] if isinstance(last, str) else [b["text"] for b in last if b.get("type") == "text"]
        question = re.sub(r"<settings>.*?</settings>\s*", "", texts[-1] if texts else "", flags=re.S)
        yield from mock_llm.chat_reply(question)
        return
    model = model or settings.model
    _log_call(model, messages)
    if settings.provider == "gemini":
        yield from _gemini_stream(system, messages, max_tokens, model)
    else:
        yield from _anthropic_stream(system, messages, max_tokens, model)


# --- Gemini ------------------------------------------------------------------------------


def get_gemini_client():
    return _gemini_client_for(get_settings().gemini_api_key)


@functools.lru_cache(maxsize=2)
def _gemini_client_for(api_key: str):
    """One client per key, so a key changed in Secrets is picked up without a restart."""
    from google import genai

    return genai.Client(api_key=api_key)


def _gemini_contents(messages: list[dict]) -> list:
    from google.genai import types

    contents = []
    for m in messages:
        blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        parts = []
        for block in blocks:
            if block.get("type") == "text":
                parts.append(types.Part(text=block["text"]))
            else:
                source = block["source"]
                parts.append(types.Part.from_bytes(data=base64.b64decode(source["data"]), mime_type=source["media_type"]))
        contents.append(types.Content(role="model" if m["role"] == "assistant" else "user", parts=parts))
    return contents


def _gemini_config(system: str, max_tokens: int, json_mode: bool):
    from google.genai import types

    settings = get_settings()
    options: dict = {"system_instruction": system, "max_output_tokens": max_tokens}
    if json_mode:
        options["response_mime_type"] = "application/json"
    if settings.effort:
        level = {"max": "XHIGH"}.get(settings.effort, settings.effort.upper())
        options["thinking_config"] = types.ThinkingConfig(thinking_level=level)
    return types.GenerateContentConfig(**options)


def _gemini_text(response) -> tuple[str, str]:
    """Return (visible text, finish reason) from a response or stream chunk, skipping thoughts."""
    candidates = response.candidates or []
    if not candidates:
        return "", ""
    candidate = candidates[0]
    finish = getattr(candidate.finish_reason, "value", candidate.finish_reason) or ""
    parts = (candidate.content.parts if candidate.content else None) or []
    return "".join(p.text for p in parts if p.text and not p.thought), str(finish)


def _gemini_blocked(response) -> bool:
    feedback = response.prompt_feedback
    return bool(feedback and feedback.block_reason)


def _log_gemini_usage(response, finish: str) -> None:
    usage = response.usage_metadata
    if usage:
        logger.info(
            "Response finish=%s prompt_tokens=%s output_tokens=%s thought_tokens=%s",
            finish, usage.prompt_token_count, usage.candidates_token_count, usage.thoughts_token_count,
        )


def _gemini_complete(system: str, messages: list, max_tokens: int, model: str, json_mode: bool) -> str:
    try:
        response = get_gemini_client().models.generate_content(
            model=model, contents=_gemini_contents(messages), config=_gemini_config(system, max_tokens, json_mode)
        )
    except Exception as exc:
        raise map_gemini_error(exc, model) from exc
    if _gemini_blocked(response):
        logger.warning("Prompt blocked: %s", response.prompt_feedback.block_reason)
        raise LLMError(REFUSAL_MESSAGE_VI)
    text, finish = _gemini_text(response)
    _log_gemini_usage(response, finish)
    if finish in GEMINI_BLOCK_REASONS and not text:
        raise LLMError(REFUSAL_MESSAGE_VI)
    if finish == "MAX_TOKENS":
        logger.warning("Response truncated by max_output_tokens=%s", max_tokens)
    return text


def _gemini_stream(system: str, messages: list, max_tokens: int, model: str) -> Iterator[str]:
    finish, last, produced = "", None, False
    try:
        chunks = get_gemini_client().models.generate_content_stream(
            model=model, contents=_gemini_contents(messages), config=_gemini_config(system, max_tokens, False)
        )
        for chunk in chunks:
            last = chunk
            if _gemini_blocked(chunk):
                yield f"_{REFUSAL_MESSAGE_VI}_"
                return
            text, chunk_finish = _gemini_text(chunk)
            finish = chunk_finish or finish
            if text:
                produced = True
                yield text
    except Exception as exc:
        raise map_gemini_error(exc, model) from exc
    if last is not None:
        _log_gemini_usage(last, finish)
    if finish in GEMINI_BLOCK_REASONS:
        yield ("\n\n" if produced else "") + f"_{REFUSAL_MESSAGE_VI}_"
    elif finish == "MAX_TOKENS":
        yield TRUNCATED_NOTE_VI


def map_gemini_error(exc: Exception, model: str) -> LLMError:
    """Convert a google-genai exception into an LLMError with a Vietnamese message."""
    if isinstance(exc, LLMError):
        return exc
    from google.genai import errors

    logger.error("Gemini call failed (%s): %s", type(exc).__name__, exc)
    if isinstance(exc, errors.APIError):
        code = exc.code
        detail = f"{exc.status or ''} {exc.message or ''} {exc.details or ''}".upper()
        if code == 401 or "API_KEY_INVALID" in detail or "API KEY NOT VALID" in detail or "API KEY EXPIRED" in detail:
            return LLMError("API key không hợp lệ. Kiểm tra biến `GEMINI_API_KEY`.")
        if code == 403:
            return LLMError("API key không có quyền dùng Gemini API hoặc model này. Kiểm tra key trong Google AI Studio.")
        if code == 404:
            return LLMError(f"Không tìm thấy model `{model}`. Kiểm tra biến `MODEL`.")
        if code == 429:
            return LLMError(quota_message(model))
        if code == 503:
            return LLMError(overloaded_message(model))
        if code == 400:
            return LLMError(f"Yêu cầu bị Gemini từ chối (mã 400): {exc.message or ''}. Nếu lỗi nhắc tới thinking, đặt `EFFORT=` (để trống).")
        return LLMError(f"Máy chủ AI gặp lỗi (mã {code}). Thử lại sau.")
    if type(exc).__module__.split(".")[0] in {"httpx", "httpx2", "httpcore", "requests"} or isinstance(exc, (ConnectionError, TimeoutError)):
        return LLMError("Không kết nối được tới Gemini API. Kiểm tra mạng.")
    return LLMError(UNEXPECTED_VI)


# --- Anthropic ---------------------------------------------------------------------------


def get_client():
    return _anthropic_client_for(get_settings().anthropic_api_key)


@functools.lru_cache(maxsize=2)
def _anthropic_client_for(api_key: str):
    import anthropic

    return anthropic.Anthropic(api_key=api_key)


def map_error(exc: Exception, model: str) -> LLMError:
    """Convert an Anthropic SDK exception into an LLMError with a Vietnamese message."""
    if isinstance(exc, LLMError):
        return exc
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        msg = "API key không hợp lệ. Kiểm tra biến `ANTHROPIC_API_KEY`."
    elif isinstance(exc, anthropic.PermissionDeniedError):
        msg = "API key không có quyền dùng model này."
    elif isinstance(exc, anthropic.NotFoundError):
        msg = f"Không tìm thấy model `{model}`. Kiểm tra biến `MODEL`."
    elif isinstance(exc, anthropic.RateLimitError):
        msg = quota_message(model)
    elif isinstance(exc, anthropic.APIConnectionError):  # includes APITimeoutError
        msg = "Không kết nối được tới Anthropic API. Kiểm tra mạng."
    elif isinstance(exc, anthropic.BadRequestError) and "credit balance" in str(exc).lower():
        msg = "Tài khoản Anthropic đã hết credit. Nạp thêm trên Anthropic Console."
    elif isinstance(exc, anthropic.APIStatusError) and exc.status_code == 529:
        msg = overloaded_message(model)
    elif isinstance(exc, anthropic.APIStatusError):
        msg = f"Máy chủ AI gặp lỗi (mã {exc.status_code}). Thử lại sau."
    else:
        msg = UNEXPECTED_VI
    logger.error("LLM call failed (%s): %s", type(exc).__name__, exc)
    return LLMError(msg)


def _anthropic_kwargs(system: str, messages: list[dict], max_tokens: int, model: str) -> dict:
    kwargs = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages}
    effort = get_settings().effort
    if effort:
        kwargs["output_config"] = {"effort": effort}
    return kwargs


def _anthropic_complete(system: str, messages: list, max_tokens: int, model: str) -> str:
    try:
        response = get_client().messages.create(**_anthropic_kwargs(system, messages, max_tokens, model))
    except Exception as exc:
        raise map_error(exc, model) from exc
    logger.info(
        "Response stop_reason=%s input_tokens=%s output_tokens=%s",
        response.stop_reason, response.usage.input_tokens, response.usage.output_tokens,
    )
    if response.stop_reason == "refusal":
        raise LLMError(REFUSAL_MESSAGE_VI)
    if response.stop_reason == "max_tokens":
        logger.warning("Response truncated by max_tokens=%s", max_tokens)
    return "".join(block.text for block in response.content if block.type == "text")


def _anthropic_stream(system: str, messages: list, max_tokens: int, model: str) -> Iterator[str]:
    try:
        with get_client().messages.stream(**_anthropic_kwargs(system, messages, max_tokens, model)) as s:
            yield from s.text_stream
            final = s.get_final_message()
    except Exception as exc:
        raise map_error(exc, model) from exc
    logger.info(
        "Stream done stop_reason=%s input_tokens=%s output_tokens=%s",
        final.stop_reason, final.usage.input_tokens, final.usage.output_tokens,
    )
    if final.stop_reason == "refusal":
        yield f"\n\n_{REFUSAL_MESSAGE_VI}_"
    elif final.stop_reason == "max_tokens":
        yield TRUNCATED_NOTE_VI
