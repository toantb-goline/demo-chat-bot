"""Writing correction: build the request, parse and validate JSON, render diff / highlight."""

from __future__ import annotations

import difflib
import html
import json
import logging
import re

from attachments import Attachment, to_content_blocks
from config import ERROR_COLORS, ERROR_LABELS_VI, ERROR_TYPES, LEVELS, get_settings
from llm_client import LLMError, complete, load_system_prompt

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

logger = logging.getLogger("tutor.correction")

JSON_REMINDER = (
    "Your previous reply was not valid JSON. Return only one valid JSON object that follows "
    "the schema, with no Markdown code fences and no text before or after it."
)
SCORE_KEYS = ["grammar", "vocabulary", "coherence", "task_achievement"]
SCORE_LABELS_VI = {
    "grammar": "Ngữ pháp",
    "vocabulary": "Từ vựng",
    "coherence": "Mạch lạc",
    "task_achievement": "Hoàn thành yêu cầu",
}
TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]")


class JSONFormatError(LLMError):
    """The model answered, but not with valid JSON (even after one retry)."""


# --- Request -----------------------------------------------------------------------------


def build_user_message(
    text: str, task: str, role: str, level: str, hint_only: bool, from_image: bool = False
) -> str:
    lines = [
        "<settings>",
        f"role: {role}",
        f"level: {level}",
        f"hint_only: {'true' if hint_only else 'false'}",
    ]
    if from_image:
        lines.append("source: attached_image")
    lines += ["</settings>", f"<task>{task or ''}</task>", "<text>", "" if from_image else text, "</text>"]
    return "\n".join(lines)


def parse_json(raw: str) -> dict:
    """Extract the JSON object from a model reply. Raises ValueError if impossible."""
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object found")
    data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON root is not an object")
    return data


def request_correction_raw(
    text: str,
    attachments: list[Attachment],
    task: str,
    role: str,
    level: str,
    hint_only: bool,
    model: str | None = None,
) -> tuple[dict, int]:
    """Call the model and parse JSON (one retry). Returns (unvalidated result, number of calls)."""
    settings = get_settings()
    binary = [a for a in attachments if a.is_binary][:1]
    from_image = bool(binary)
    if settings.mock_llm:
        import mock_llm

        return mock_llm.correction(text, role, from_image), 1
    user_text = build_user_message(text, task, role, level, hint_only, from_image)
    content = to_content_blocks(binary, include_binary=True) + [{"type": "text", "text": user_text}]
    system = load_system_prompt("correction_system")

    raw = complete(system, [{"role": "user", "content": content}], settings.max_tokens_correction, model, json_mode=True)
    try:
        return parse_json(raw), 1
    except ValueError as exc:
        logger.warning("Invalid JSON from model (%s); retrying once. Reply head: %r", exc, raw[:200])

    retry_content = content + [{"type": "text", "text": JSON_REMINDER}]
    raw = complete(system, [{"role": "user", "content": retry_content}], settings.max_tokens_correction, model, json_mode=True)
    try:
        return parse_json(raw), 2
    except ValueError as exc:
        logger.error("Invalid JSON after retry (%s). Reply head: %r", exc, raw[:200])
        raise JSONFormatError("AI trả kết quả không đúng định dạng. Hãy thử lại, hoặc rút ngắn bài viết.") from exc


def _as_text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _score(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    number = max(0.0, min(10.0, number))
    return int(number) if number.is_integer() else round(number, 1)


def validate(result: dict, original_text: str, hint_only: bool = False) -> dict:
    """Normalize the model output. Drops errors whose `original` is not in the source text."""
    transcribed = result.get("transcribed_text")
    transcribed = transcribed if isinstance(transcribed, str) and transcribed.strip() else None
    base = transcribed or original_text

    errors = []
    for err in result.get("errors") or []:
        if not isinstance(err, dict):
            continue
        original = err.get("original")
        if not isinstance(original, str) or not original.strip() or original not in base:
            logger.info("Dropping error not found in text: %r", original)
            continue
        err_type = err.get("type") if err.get("type") in ERROR_TYPES else "grammar"
        correction = err.get("correction")
        errors.append(
            {
                "original": original,
                "correction": None if hint_only or not isinstance(correction, str) else correction,
                "type": err_type,
                "explanation_vi": _as_text(err.get("explanation_vi")),
                "hint_vi": _as_text(err.get("hint_vi")),
                "example": _as_text(err.get("example")),
            }
        )

    suggestions = []
    for sug in result.get("suggestions") or []:
        if isinstance(sug, dict) and (_as_text(sug.get("improved")) or _as_text(sug.get("reason_vi"))):
            suggestions.append(
                {
                    "original": _as_text(sug.get("original")),
                    "improved": _as_text(sug.get("improved")),
                    "reason_vi": _as_text(sug.get("reason_vi")),
                }
            )

    teacher = result.get("teacher")
    if isinstance(teacher, dict):
        scores = teacher.get("scores") if isinstance(teacher.get("scores"), dict) else {}
        teacher = {
            "scores": {k: _score(scores.get(k)) for k in SCORE_KEYS},
            "comment_for_student_vi": _as_text(teacher.get("comment_for_student_vi")),
        }
    else:
        teacher = None

    corrected = result.get("corrected_text")
    if hint_only or not isinstance(corrected, str) or not corrected.strip():
        corrected = base

    level = result.get("estimated_level")
    return {
        "transcribed_text": transcribed,
        "corrected_text": corrected,
        "errors": errors,
        "suggestions": suggestions,
        "overall_feedback_vi": _as_text(result.get("overall_feedback_vi")),
        "estimated_level": level if level in LEVELS[1:] else "",
        "teacher": teacher,
    }


def request_correction(
    text: str,
    attachments: list[Attachment],
    task: str,
    role: str,
    level: str,
    hint_only: bool,
    model: str | None = None,
) -> dict:
    raw, _ = request_correction_raw(text, attachments, task, role, level, hint_only, model)
    return validate(raw, text, hint_only)


# --- Rendering ---------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text)


def _esc(token: str) -> str:
    return html.escape(token).replace("\n", "<br>")


def render_diff_html(original: str, corrected: str) -> str:
    """Word-level diff: deletions struck through in red, insertions in green."""
    a, b = _tokens(original), _tokens(corrected)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(_esc("".join(a[i1:i2])))
            continue
        if op in ("delete", "replace"):
            out.append(f'<del style="color:#c0392b">{_esc("".join(a[i1:i2]))}</del>')
        if op in ("insert", "replace"):
            out.append(
                '<ins style="color:#1e8449;text-decoration:none;font-weight:600">'
                f'{_esc("".join(b[j1:j2]))}</ins>'
            )
    return "".join(out)


def render_highlight_html(original: str, errors: list[dict]) -> str:
    """Highlight error locations (hint-only mode). Errors not found are skipped."""
    spans: list[tuple[int, int, dict]] = []
    cursor = 0
    for err in errors:
        needle = err.get("original") or ""
        if not needle:
            continue
        pos = original.find(needle, cursor)
        if pos == -1:
            pos = original.find(needle)  # model may list errors out of order
            if pos == -1 or any(s < pos + len(needle) and pos < e for s, e, _ in spans):
                continue
        spans.append((pos, pos + len(needle), err))
        cursor = pos + len(needle)

    spans.sort(key=lambda s: s[0])
    out, last = [], 0
    for start, end, err in spans:
        if start < last:  # overlapping span
            continue
        color = ERROR_COLORS.get(err.get("type"), ERROR_COLORS["grammar"])
        title = html.escape(err.get("hint_vi") or ERROR_LABELS_VI.get(err.get("type"), ""), quote=True)
        out.append(_esc(original[last:start]))
        out.append(
            f'<mark style="background:{color};color:#1f1f1f;border-radius:3px;padding:0 2px" '
            f'title="{title}">{_esc(original[start:end])}</mark>'
        )
        last = end
    out.append(_esc(original[last:]))
    return "".join(out)


def result_to_markdown(result: dict, original: str, hint_only: bool = False) -> str:
    lines = ["## Kết quả sửa bài", ""]
    if result.get("transcribed_text"):
        lines += ["### Văn bản nhận dạng", "", result["transcribed_text"], ""]
    else:
        lines += ["### Bài gốc", "", original, ""]
    if not hint_only:
        lines += ["### Bản đã sửa", "", result.get("corrected_text", ""), ""]
    errors = result.get("errors") or []
    lines += [f"### Lỗi ({len(errors)})", ""]
    for i, err in enumerate(errors, 1):
        label = ERROR_LABELS_VI.get(err["type"], err["type"])
        if hint_only:
            lines.append(f"{i}. **[{label}]** \"{err['original']}\" — Gợi ý: {err['hint_vi']}")
        else:
            lines.append(f"{i}. **[{label}]** \"{err['original']}\" → \"{err.get('correction') or ''}\"")
            if err.get("explanation_vi"):
                lines.append(f"   - {err['explanation_vi']}")
            if err.get("example"):
                lines.append(f"   - Ví dụ: _{err['example']}_")
    if not errors:
        lines.append("Không phát hiện lỗi.")
    lines.append("")
    if result.get("suggestions"):
        lines += ["### Gợi ý nâng cấp", ""]
        for sug in result["suggestions"]:
            if hint_only:
                lines.append(f"- {sug['reason_vi']}")
            else:
                lines.append(f"- \"{sug['original']}\" → \"{sug['improved']}\": {sug['reason_vi']}")
        lines.append("")
    lines += ["### Nhận xét chung", "", result.get("overall_feedback_vi", "")]
    if result.get("estimated_level"):
        lines += ["", f"**Trình độ ước tính:** {result['estimated_level']}"]
    teacher = result.get("teacher")
    if teacher:
        lines += ["", "### Điểm theo tiêu chí (thang 10)", ""]
        for key in SCORE_KEYS:
            lines.append(f"- {SCORE_LABELS_VI[key]}: {teacher['scores'].get(key, 0)}")
        lines += ["", "### Nhận xét gửi học sinh", "", teacher.get("comment_for_student_vi", "")]
    return "\n".join(lines).strip() + "\n"


def summarize_for_history(result: dict, hint_only: bool = False) -> str:
    """Compact text version of a correction, sent as context in later chat turns."""
    lines = ["[Kết quả sửa bài trước đó]"]
    if result.get("transcribed_text"):
        lines.append(f"Văn bản nhận dạng: {result['transcribed_text']}")
    if not hint_only:
        lines.append(f"Bản đã sửa: {result.get('corrected_text', '')}")
    for err in result.get("errors") or []:
        if hint_only:
            lines.append(f"- [{err['type']}] \"{err['original']}\" (chỉ gợi ý, chưa cho đáp án)")
        else:
            lines.append(f"- [{err['type']}] \"{err['original']}\" → \"{err.get('correction') or ''}\"")
    if result.get("overall_feedback_vi"):
        lines.append(f"Nhận xét: {result['overall_feedback_vi']}")
    return "\n".join(lines)


def practice_prompt(result: dict) -> str:
    """User message for the 'practice these errors' button."""
    items = []
    for err in result.get("errors") or []:
        label = ERROR_LABELS_VI.get(err["type"], err["type"])
        items.append(f"- {label}: \"{err['original']}\"")
    listing = "\n".join(items) if items else "- (không có lỗi cụ thể, hãy ôn các điểm ngữ pháp trong bài)"
    return (
        "Mình muốn luyện lại đúng các lỗi vừa mắc dưới đây: khoảng 5 câu bài tập, "
        "hỏi từng câu một và chưa cho đáp án.\n" + listing
    )
