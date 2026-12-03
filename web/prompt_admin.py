"""Web chat commands that change the tutor's behaviour at runtime: /update-prompt, /rules, /help.

Changes apply at once to every session of this server process (llm_client prompt overrides).
When GITHUB_TOKEN and GITHUB_REPO are set they are also committed to the repo, so they survive
restarts and the deployed app picks them up. Anyone with the link can use these commands for now;
roles (teacher / student) will come with login later.
"""

from __future__ import annotations

import base64
import difflib
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

import llm_client
from config import get_settings
from correction import parse_json

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

logger = logging.getLogger("tutor.admin")

EDITABLE_PROMPTS = {
    "chat_system": "💬 Hỏi đáp",
    "correction_system": "✍️ Sửa bài",
    "lesson_system": "🎯 Luyện tập",
}
MODE_TO_PROMPT = {"chat": "chat_system", "correct": "correction_system", "lesson": "lesson_system"}
CORRECTION_SCHEMA_KEYS = [
    '"transcribed_text"', '"corrected_text"', '"errors"', '"suggestions"',
    '"overall_feedback_vi"', '"estimated_level"', '"teacher"',
]
MAX_PROMPT_CHARS = 20000
MAX_RULE_CHARS = 300
COMMANDS = {
    "/update-prompt": "update-prompt",
    "/update-promt": "update-prompt",  # common typo
    "/rules": "rules",
    "/rule": "rules",
    "/help": "help",
}
REMOVE_WORDS = {"remove", "delete", "xóa", "xoá", "xoa"}
# Words showing the teacher meant one mode; without them a rule applies to every mode.
MODE_WORDS = ("chế độ", "hỏi đáp", "sửa bài", "chấm bài", "luyện tập", "bài luyện", "chat mode", "lesson", "correct", "practice")
MODE_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"(?:in|for|during)\s+(?:the\s+)?(?:chat|q&a|question[- ]and[- ]answer|lesson|practice|correction|correct|writing[- ]correction)"
    r"(?:\s+mode|\s+sessions?)?"
    r"|when\s+(?:correcting|reviewing|marking)\s+(?:writing|essays?|texts?|paragraphs?)"
    r"|in\s+(?:lessons?|practice\s+sessions?)"
    r")\s*,\s*",
    re.IGNORECASE,
)


def strip_mode_prefix(rule: str) -> str:
    """'In chat mode, always praise...' -> 'Always praise...'."""
    stripped = MODE_PREFIX_RE.sub("", rule, count=1).strip()
    return stripped[:1].upper() + stripped[1:] if stripped else rule


def mentions_mode(request: str) -> bool:
    text = request.lower()
    return any(word in text for word in MODE_WORDS)
GITHUB_API = "https://api.github.com"

HELP_VI = """**⚙️ Lệnh chỉnh hành vi gia sư AI** (áp dụng cho mọi người dùng):

- `/update-prompt <mô tả>`: sửa prompt theo hướng bạn mô tả. Bot đề xuất bản sửa, bạn bấm **✅ Áp dụng** để dùng.
  Ví dụ: `/update-prompt Ở chế độ Luyện tập cho 8 câu thay vì 5`
- `/rules <luật>`: thêm một luật ngắn, áp dụng cho mọi chế độ. Ví dụ: `/rules Luôn khen một điểm làm tốt trước khi chỉ lỗi`
- `/rules` hoặc `/rules list`: xem danh sách luật.
- `/rules remove <số>`: xóa luật theo số thứ tự.
- `/help`: xem hướng dẫn này.

Lệnh không được gửi cho gia sư AI như tin nhắn học tập, và không bị lưu vào bài tải về."""


class AdminError(Exception):
    def __init__(self, message_vi: str):
        super().__init__(message_vi)
        self.message_vi = message_vi


@dataclass
class Command:
    name: str  # "update-prompt" | "rules" | "help" | "unknown"
    arg: str
    raw_name: str


def parse_command(text: str) -> Command | None:
    """Return a Command when the text starts with '/', else None."""
    text = (text or "").strip()
    if not text.startswith("/"):
        return None
    parts = text.split(maxsplit=1)
    head = parts[0].lower()
    return Command(COMMANDS.get(head, "unknown"), parts[1].strip() if len(parts) > 1 else "", parts[0])


def needs_llm(command: Command) -> bool:
    if command.name == "update-prompt":
        return bool(command.arg)
    if command.name == "rules":
        words = command.arg.split()
        return bool(words) and words[0].lower() not in {"list", *REMOVE_WORDS}
    return False


def command_message(text: str, level: str = "info") -> dict:
    return {"role": "assistant", "kind": "command", "level": level, "text": text}


# --- Persistence ---------------------------------------------------------------------------


def _github_request(method: str, url: str, token: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    request.add_header("User-Agent", "english-tutor-demo")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def github_save(path: str, text: str, message: str) -> str:
    """Create or update a file on the configured branch. Returns the commit sha."""
    settings = get_settings()
    url = f"{GITHUB_API}/repos/{settings.github_repo}/contents/{path}"
    sha = None
    try:
        sha = _github_request("GET", f"{url}?ref={settings.github_branch}", settings.github_token).get("sha")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    body = {
        "message": message,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        "branch": settings.github_branch,
    }
    if sha:
        body["sha"] = sha
    result = _github_request("PUT", url, settings.github_token, body)
    return (result.get("commit") or {}).get("sha", "")


def _github_error_vi(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 401:
            return "GITHUB_TOKEN không hợp lệ hoặc đã hết hạn."
        if exc.code in (403, 404):
            return "GITHUB_TOKEN không có quyền ghi (Contents: Read and write) vào GITHUB_REPO, hoặc repo/nhánh không tồn tại."
        if exc.code == 409:
            return "Xung đột phiên bản file trên GitHub, hãy thử lại."
        return f"GitHub trả lỗi {exc.code}."
    return "Không kết nối được tới GitHub."


def save_prompt(name: str, text: str) -> tuple[str, str]:
    """Apply a prompt text for everyone now; also commit it when GitHub is configured.

    Returns (level, note_vi) describing where the change is stored.
    """
    llm_client.set_prompt_override(name, text)
    settings = get_settings()
    if not settings.github_enabled:
        return "warning", (
            "⚠️ Chưa cấu hình `GITHUB_TOKEN` và `GITHUB_REPO`, nên thay đổi chỉ giữ tới khi app khởi động lại "
            "(Streamlit Cloud cho app ngủ sau 12 giờ không dùng)."
        )
    try:
        sha = github_save(f"web/prompts/{name}.md", text.strip() + "\n", f"Update {name} via web chat command")
    except Exception as exc:  # the change still applies in memory
        logger.error("GitHub save failed for %s: %s", name, exc)
        return "warning", f"⚠️ Đã áp dụng nhưng chưa lưu được lên GitHub: {_github_error_vi(exc)} Thay đổi sẽ mất khi app khởi động lại."
    return "success", f"Đã lưu lên GitHub (commit `{sha[:7]}`, nhánh `{settings.github_branch}`). Add-on Google Docs cần chạy lại `build_addon.py --push`."


# --- /rules ----------------------------------------------------------------------------------


def render_rules_file(rules: list[str]) -> str:
    """rules.md text: keep the current heading and comment, replace the bullet list."""
    keep = [line for line in llm_client.load_prompt("rules").splitlines() if not line.strip().startswith(("- ", "* "))]
    head = "\n".join(keep).rstrip() or "# Teacher rules"
    bullets = "\n".join(f"- {rule}" for rule in rules)
    return f"{head}\n\n{bullets}".rstrip() + "\n"


def list_rules_message() -> dict:
    rules = llm_client.load_rules()
    if not rules:
        return command_message("Chưa có luật nào. Thêm bằng `/rules <luật>`, ví dụ: `/rules Luôn khen một điểm làm tốt trước khi chỉ lỗi`.")
    lines = "\n".join(f"{i}. {rule}" for i, rule in enumerate(rules, 1))
    return command_message(f"**Luật hiện tại** (áp dụng cho mọi chế độ):\n\n{lines}\n\nXóa: `/rules remove <số>`.")


def remove_rule(arg: str) -> dict:
    rules = llm_client.load_rules()
    match = re.search(r"\d+", arg)
    if not match or not 1 <= int(match.group()) <= len(rules):
        return command_message(f"Hãy ghi số thứ tự luật cần xóa (1–{len(rules)}). Xem danh sách: `/rules list`.", "error")
    index = int(match.group()) - 1
    removed = rules.pop(index)
    level, note = save_prompt("rules", render_rules_file(rules))
    return command_message(f"Đã xóa luật {index + 1}: _{removed}_\n\n{note}", "success" if level == "success" else level)


def add_rules(arg: str, mode: str, model: str | None) -> dict:
    settings = get_settings()
    if settings.mock_llm:
        new_rules = [arg.strip()]
        summary = "(MOCK_LLM: luật được lưu nguyên văn, không qua AI chuẩn hóa.)"
    else:
        result = _ask_editor("add_rule", arg, mode, model)
        if result.get("refused"):
            return command_message(f"Không thêm luật: {result.get('reason_vi') or 'yêu cầu không phù hợp.'}", "warning")
        new_rules = [r.strip() for r in result.get("rules") or [] if isinstance(r, str) and r.strip()]
        if not mentions_mode(arg):  # the model sometimes scopes a rule to the current mode on its own
            new_rules = [strip_mode_prefix(r) for r in new_rules]
        summary = result.get("summary_vi") or ""
    new_rules = [r[:MAX_RULE_CHARS] for r in new_rules]
    if not new_rules:
        return command_message("Không tạo được luật từ yêu cầu này. Hãy viết cụ thể hơn.", "error")
    rules = llm_client.load_rules() + new_rules
    level, note = save_prompt("rules", render_rules_file(rules))
    added = "\n".join(f"- {r}" for r in new_rules)
    return command_message(f"**Đã thêm luật** (áp dụng ngay cho mọi người dùng):\n\n{added}\n\n{summary}\n\n{note}".strip(), level)


# --- /update-prompt --------------------------------------------------------------------------


def _ask_editor(task: str, request: str, mode: str, model: str | None) -> dict:
    prompts = "\n".join(
        f'<prompt name="{name}">\n{llm_client.load_prompt(name)}\n</prompt>' for name in EDITABLE_PROMPTS
    )
    rules = "\n".join(llm_client.load_rules()) or "(none)"
    user = (
        f"<task>{task}</task>\n<request>{request}</request>\n<current_mode>{mode}</current_mode>\n"
        f"{prompts}\n<rules>\n{rules}\n</rules>"
    )
    raw = llm_client.complete(
        llm_client.load_prompt("prompt_editor_system"),
        [{"role": "user", "content": user}],
        max(get_settings().max_tokens_correction, 4000),
        model,
        json_mode=True,
    )
    try:
        return parse_json(raw)
    except ValueError as exc:
        raise AdminError("AI trả kết quả không đúng định dạng. Hãy thử lại hoặc viết yêu cầu ngắn gọn hơn.") from exc


def check_new_prompt(target: str, new_text: str, old_text: str) -> str | None:
    """Vietnamese reason when a proposed prompt must be rejected, else None."""
    if not new_text.strip():
        return "Bản đề xuất rỗng."
    if len(new_text) > MAX_PROMPT_CHARS:
        return f"Bản đề xuất quá dài (> {MAX_PROMPT_CHARS} ký tự)."
    if new_text.strip() == old_text.strip():
        return "Bản đề xuất không khác bản hiện tại."
    if target == "correction_system":
        missing = [k for k in CORRECTION_SCHEMA_KEYS if k in old_text and k not in new_text]
        if missing:
            return "Bản đề xuất làm mất định dạng JSON của chế độ Sửa bài (" + ", ".join(missing) + ")."
    if "minors" in old_text and "minors" not in new_text:
        return "Bản đề xuất bỏ mất yêu cầu nội dung phù hợp với học sinh vị thành niên."
    return None


def propose_prompt_update(arg: str, mode: str, model: str | None) -> dict:
    if get_settings().mock_llm:
        return command_message("`/update-prompt` cần AI thật. Tắt `MOCK_LLM` và đặt API key.", "error")
    result = _ask_editor("edit_prompt", arg, mode, model)
    if result.get("refused"):
        return command_message(f"Không sửa prompt: {result.get('reason_vi') or 'yêu cầu không phù hợp.'}", "warning")
    target = result.get("target")
    if target not in EDITABLE_PROMPTS:
        return command_message("AI không xác định được prompt cần sửa. Hãy nói rõ chế độ (Hỏi đáp, Sửa bài hay Luyện tập).", "error")
    old_text = llm_client.load_prompt(target)
    new_text = (result.get("new_prompt") or "").strip()
    problem = check_new_prompt(target, new_text, old_text)
    if problem:
        return command_message(f"Không áp dụng được: {problem}", "error")
    return {
        "role": "assistant",
        "kind": "prompt_proposal",
        "target": target,
        "old_text": old_text,
        "new_text": new_text,
        "summary_vi": result.get("summary_vi") or "",
        "request": arg,
        "status": "pending",
    }


def proposal_diff(msg: dict) -> str:
    return "\n".join(
        difflib.unified_diff(
            msg["old_text"].splitlines(), msg["new_text"].splitlines(),
            fromfile=f"{msg['target']} (hiện tại)", tofile=f"{msg['target']} (đề xuất)", lineterm="", n=1,
        )
    )


def apply_proposal(msg: dict) -> None:
    """Apply a pending proposal in place (msg gets status and note)."""
    if msg.get("status") != "pending":
        return
    if llm_client.load_prompt(msg["target"]).strip() != msg["old_text"].strip():
        msg.update(status="stale", note="Prompt đã được thay đổi sau khi đề xuất này được tạo. Hãy gửi lại lệnh `/update-prompt`.")
        return
    level, note = save_prompt(msg["target"], msg["new_text"])
    msg.update(status="applied", note=f"Đã áp dụng cho mọi người dùng. {note}", note_level=level)


def run(command: Command, mode: str, model: str | None) -> dict:
    """Execute a command and return the assistant message to show."""
    try:
        if command.name == "help":
            return command_message(HELP_VI)
        if command.name == "rules":
            words = command.arg.split()
            if not words or words[0].lower() == "list":
                return list_rules_message()
            if words[0].lower() in REMOVE_WORDS:
                return remove_rule(command.arg)
            return add_rules(command.arg, mode, model)
        if command.name == "update-prompt":
            if not command.arg:
                return command_message("Hãy mô tả thay đổi, ví dụ: `/update-prompt Ở chế độ Luyện tập cho 8 câu thay vì 5`.", "error")
            return propose_prompt_update(command.arg, mode, model)
    except AdminError as exc:
        return command_message(exc.message_vi, "error")
    return command_message(f"Không có lệnh `{command.raw_name}`.\n\n{HELP_VI}", "error")
