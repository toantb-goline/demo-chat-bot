"""Streamlit entry point: a ChatGPT/Claude-like chat for English tutoring.

Run from the repo root: streamlit run web/app.py
"""

from __future__ import annotations

import base64
import html
import importlib
import logging
import sys
import uuid
from pathlib import Path

import streamlit as st

# Project modules in dependency order (a module is listed after the ones it imports).
PROJECT_MODULES = ["config", "attachments", "llm_client", "mock_llm", "correction", "prompt_admin"]


def reload_changed_modules() -> None:
    """Re-import project modules whose .py file changed after they were imported.

    Streamlit Community Cloud pulls new commits and re-runs app.py, but without a file watcher
    it keeps the old copies of already imported modules until the app is rebooted. Each project
    module records its file time at import (SOURCE_MTIME); a different time on disk, or a module
    from before this mechanism (no SOURCE_MTIME), means it is stale. Then every loaded project
    module is reloaded in dependency order, so none keeps references to stale functions.
    Runtime prompt overrides (llm_client) reset; prompts saved to GitHub are read back from the pulled files.
    """
    here = Path(__file__).parent
    stale = [
        name
        for name in PROJECT_MODULES
        if name in sys.modules
        and (here / f"{name}.py").is_file()
        and getattr(sys.modules[name], "SOURCE_MTIME", None) != (here / f"{name}.py").stat().st_mtime
    ]
    if stale:
        for name in PROJECT_MODULES:
            if name in sys.modules:
                importlib.reload(sys.modules[name])
        logging.getLogger("tutor.app").info("Reloaded project modules after code change: %s", ", ".join(stale))


reload_changed_modules()

from config import ERROR_COLORS, ERROR_LABELS_VI, ERROR_TYPES, LEVELS, MAX_CHAT_HISTORY, get_settings  # noqa: E402

settings = get_settings()

st.set_page_config(
    page_title=settings.app_title,
    page_icon="📝",
    layout="centered",
    initial_sidebar_state="auto",  # expanded on desktop, collapsed on phones
)

# --- Configuration gate (before drawing anything else) -----------------------------------
_missing = settings.missing_required()
if _missing:
    names = ", ".join(f"`{name}`" for name in _missing)
    _hint = settings.missing_key_hint()
    st.error(
        f"**Thiếu cấu hình bắt buộc:** {names} (nhà cung cấp AI: `{settings.provider}`)\n\n"
        + (f"**{_hint}**\n\n" if _hint else "")
        + "Muốn thử giao diện khi chưa có key: đặt `MOCK_LLM = \"true\"`.\n\n"
        "- **Chạy local:** mở file `.env` ở thư mục gốc repo (tạo từ `.env.example` nếu chưa có), "
        "điền giá trị cho biến trên rồi chạy lại `streamlit run web/app.py`.\n"
        "- **Khi deploy:** khai báo biến trên trong **Secrets** (Streamlit Community Cloud) hoặc "
        "**Environment Variables** của nền tảng (Render, Railway, Hugging Face Spaces, Docker), "
        "rồi khởi động lại app."
    )
    st.stop()

_key_problem = settings.key_problem()
if _key_problem:
    st.error(
        f"**API key không đúng loại.** {_key_problem}\n\n"
        "Sửa trong **Secrets** (Streamlit Community Cloud) hoặc file `.env` (local), rồi tải lại trang. "
        "Muốn thử giao diện khi chưa có key: đặt `MOCK_LLM = \"true\"`."
    )
    st.stop()

from attachments import SUPPORTED_EXTS, AttachmentError, process_upload, to_content_blocks, validate_upload  # noqa: E402
from correction import (  # noqa: E402
    SCORE_KEYS,
    SCORE_LABELS_VI,
    practice_prompt,
    render_diff_html,
    render_highlight_html,
    request_correction,
    result_to_markdown,
    summarize_for_history,
)
from llm_client import LLMError, load_system_prompt, stream  # noqa: E402
import prompt_admin  # noqa: E402

logger = logging.getLogger("tutor.app")
ss = st.session_state

MODE_LABELS = {"chat": "💬 Hỏi đáp", "correct": "✍️ Sửa bài", "lesson": "🎯 Luyện tập"}
NOT_FOR_MODEL = {"error", "command", "prompt_proposal"}  # assistant message kinds never sent to the tutor
STREAMING_PROMPTS = {"chat": "chat_system", "lesson": "lesson_system"}  # modes answered as streamed text
PLACEHOLDERS = {
    "chat": "Hỏi gia sư về ngữ pháp, từ vựng, bài tập...",
    "correct": "Dán đoạn văn cần sửa, hoặc bấm 📎 để đính kèm ảnh/file bài viết...",
    "lesson": "Nhập chủ đề muốn luyện (VD: thì quá khứ đơn), hoặc câu trả lời của bạn...",
}
ROLE_LABELS = {"student": "Học sinh", "teacher": "Giáo viên"}
NEW_CHAT_TITLE = "Cuộc trò chuyện mới"
TITLE_CHARS = 40

SAMPLE_A2 = (
    "My favourite hobby is play football. I play it with my friend every weekends. "
    "Football make me feel happy and healthy. Last week, my team win a match and we was very excited."
)
SAMPLE_B1 = (
    "In my opinion, students should wear uniform. Firstly, uniform help students looks more neat. "
    "Secondly, it save money for parents because they don't need buy many clothes. "
    "However, some students thinks uniforms is boring."
)
SUGGESTIONS = [
    {"label": "✍️ Sửa đoạn văn của tôi", "mode": "correct", "text": SAMPLE_A2},
    {
        "label": "📘 Giải thích thì hiện tại hoàn thành",
        "mode": "chat",
        "text": "Giải thích giúp mình thì hiện tại hoàn thành (present perfect).",
    },
    {
        "label": "🎯 Luyện tập mạo từ a/an/the",
        "mode": "lesson",
        "text": "Mình muốn luyện tập mạo từ a/an/the.",
    },
    {
        "label": "🧑‍🏫 Chấm bài theo tiêu chí (giáo viên)",
        "mode": "correct",
        "role": "teacher",
        "text": SAMPLE_B1,
    },
]


# --- State -------------------------------------------------------------------------------


def new_chat() -> None:
    active = ss.chats.get(ss.get("active_chat_id"))
    if active is not None and not active["messages"]:
        return  # reuse the empty chat instead of piling up blank ones
    chat_id = uuid.uuid4().hex[:8]
    ss.chats[chat_id] = {"title": NEW_CHAT_TITLE, "messages": []}
    ss.active_chat_id = chat_id


def switch_chat(chat_id: str) -> None:
    ss.active_chat_id = chat_id


def init_state() -> None:
    if "chats" not in ss:
        ss.chats = {}
        ss.api_calls = 0
        new_chat()
    ss.setdefault("mode", "chat")
    ss.setdefault("role", "student")
    ss.setdefault("level", "auto")
    ss.setdefault("task", "")
    ss.setdefault("flash", [])
    # Follow MODEL when it changes (e.g. edited in Secrets), even in an already open tab.
    if ss.get("model_default") != settings.model or ss.get("model") not in settings.model_options:
        ss.model = settings.model
        ss.model_default = settings.model


def apply_suggestion(index: int) -> None:
    item = SUGGESTIONS[index]
    ss.mode = item["mode"]
    if item.get("role"):
        ss.role = item["role"]
    ss.chat_input = item["text"]


def queue_practice(result: dict) -> None:
    ss.pending_send = {"mode": "lesson", "text": practice_prompt(result)}


def log_feedback(key: str) -> None:
    value = ss.get(f"fb_{key}")
    logger.info("User feedback on %s: %s", key, {1: "up", 0: "down"}.get(value, value))


def calls_left() -> int:
    return max(settings.max_calls_per_session - ss.api_calls, 0)


def hint_only_active() -> bool:
    return ss.role == "student" and bool(ss.get("hint_only", False))


# --- Rendering helpers -------------------------------------------------------------------


def esc(text: str) -> str:
    return html.escape(text or "").replace("\n", "<br>")


def render_user_message(msg: dict) -> None:
    with st.chat_message("user"):
        parts = []
        if msg.get("command"):
            parts.append('<div class="mode-badge">⚙️ Lệnh</div>')
        elif msg.get("mode") in ("correct", "lesson"):
            parts.append(f'<div class="mode-badge">{MODE_LABELS[msg["mode"]]}</div>')
        items = []
        for att in msg.get("attachments") or []:
            if att.thumbnail:
                data = base64.b64encode(att.thumbnail).decode("ascii")
                items.append(f'<img class="att-thumb" src="data:image/jpeg;base64,{data}" alt="{esc(att.name)}">')
            else:
                icon = "📄" if att.kind != "pdf_scan" else "🖨️"
                items.append(f'<span class="att-chip">{icon} {esc(att.name)}</span>')
        if items:
            parts.append(f'<div class="att-row">{"".join(items)}</div>')
        if msg.get("text"):
            parts.append(f'<div class="user-text">{esc(msg["text"])}</div>')
        st.html("".join(parts))


def render_errors(errors: list[dict], hint_only: bool) -> None:
    cards = []
    for err_type in ERROR_TYPES:
        group = [e for e in errors if e["type"] == err_type]
        if not group:
            continue
        color = ERROR_COLORS[err_type]
        label = ERROR_LABELS_VI[err_type]
        cards.append(f'<div class="err-group"><span class="err-tag" style="background:{color}">{label} ({len(group)})</span>')
        for err in group:
            if hint_only:
                body = (
                    f'<div class="err-change"><mark style="background:{color};color:#1f1f1f">{esc(err["original"])}</mark></div>'
                    f'<div class="err-text">💡 {esc(err["hint_vi"])}</div>'
                )
            else:
                body = (
                    f'<div class="err-change"><del>{esc(err["original"])}</del> → '
                    f'<ins>{esc(err.get("correction") or "")}</ins></div>'
                )
                if err.get("explanation_vi"):
                    body += f'<div class="err-text">{esc(err["explanation_vi"])}</div>'
                if err.get("example"):
                    body += f'<div class="err-example">Ví dụ: <i>{esc(err["example"])}</i></div>'
            cards.append(f'<div class="err-card" style="border-left-color:{color}">{body}</div>')
        cards.append("</div>")
    st.html("".join(cards))


def render_correction_card(msg: dict, key: str) -> None:
    result = msg["result"]
    hint_only = msg.get("hint_only", False)
    original = msg.get("original") or ""
    base = result.get("transcribed_text") or original
    errors = result.get("errors") or []

    # 1. Transcribed text (image / scanned PDF)
    if result.get("transcribed_text"):
        with st.expander("📷 Văn bản nhận dạng từ ảnh/PDF"):
            st.html(f'<div class="tutor-box">{esc(result["transcribed_text"])}</div>')

    # 2. Diff or highlight
    if hint_only:
        st.markdown("**🔦 Vị trí lỗi** _(di chuột/chạm vào chỗ tô màu để xem gợi ý)_")
        st.html(f'<div class="tutor-box">{render_highlight_html(base, errors)}</div>')
    else:
        st.markdown("**✍️ Bài đã sửa**")
        st.html(f'<div class="tutor-box">{render_diff_html(base, result.get("corrected_text") or base)}</div>')

    # 3. Errors grouped by type
    if errors:
        st.markdown(f"**🔎 Lỗi ({len(errors)})**")
        render_errors(errors, hint_only)
    else:
        st.success("Không phát hiện lỗi. Bài viết tốt lắm! 🎉")

    # 4. Suggestions
    suggestions = result.get("suggestions") or []
    if suggestions:
        st.markdown("**🌱 Gợi ý nâng cấp**")
        rows = []
        for sug in suggestions:
            if hint_only or not sug.get("improved"):
                rows.append(f'<li>{esc(sug["reason_vi"])}</li>')
            else:
                rows.append(
                    f'<li><span class="sug-old">{esc(sug["original"])}</span> → '
                    f'<span class="sug-new">{esc(sug["improved"])}</span>'
                    f'<div class="err-text">{esc(sug["reason_vi"])}</div></li>'
                )
        st.html(f'<ul class="sug-list">{"".join(rows)}</ul>')

    # 5. Overall feedback, level, teacher block
    st.markdown("**💬 Nhận xét chung**")
    level = result.get("estimated_level")
    level_html = f' <span class="level-badge">Trình độ ước tính: {esc(level)}</span>' if level else ""
    st.html(f'<div class="feedback">{esc(result.get("overall_feedback_vi", ""))}{level_html}</div>')

    teacher = result.get("teacher")
    if teacher:
        st.markdown("**🧑‍🏫 Điểm theo tiêu chí (thang 10)**")
        cols = st.columns(len(SCORE_KEYS))
        for col, score_key in zip(cols, SCORE_KEYS):
            col.metric(SCORE_LABELS_VI[score_key], teacher["scores"].get(score_key, 0))
        if teacher.get("comment_for_student_vi"):
            st.markdown("**Nhận xét gửi học sinh** _(bấm biểu tượng copy ở góc khung)_")
            st.code(teacher["comment_for_student_vi"], language=None, wrap_lines=True)

    # 6. Actions
    col_practice, col_download, col_feedback = st.columns([3, 2, 2], vertical_alignment="center")
    col_practice.button(
        "🔁 Luyện lại các lỗi này",
        key=f"practice_{key}",
        on_click=queue_practice,
        args=(result,),
        disabled=calls_left() == 0,
    )
    col_download.download_button(
        "⬇️ Tải kết quả",
        data=result_to_markdown(result, original, hint_only),
        file_name="ket-qua-sua-bai.md",
        mime="text/markdown",
        key=f"download_{key}",
    )
    with col_feedback:
        st.feedback("thumbs", key=f"fb_{key}", on_change=log_feedback, args=(key,))


def resolve_proposal(msg: dict, apply: bool) -> None:
    if apply:
        prompt_admin.apply_proposal(msg)
    elif msg.get("status") == "pending":
        msg["status"] = "cancelled"


def render_prompt_proposal(msg: dict, key: str) -> None:
    label = prompt_admin.EDITABLE_PROMPTS.get(msg["target"], msg["target"])
    st.markdown(f"**✏️ Đề xuất sửa prompt chế độ {label}**\n\n{msg.get('summary_vi') or ''}")
    with st.expander("Xem thay đổi chi tiết"):
        st.code(prompt_admin.proposal_diff(msg) or "(không có khác biệt)", language="diff", wrap_lines=True)
    status = msg.get("status")
    if status == "pending":
        col_apply, col_cancel, _ = st.columns([2, 1, 3])
        col_apply.button("✅ Áp dụng", key=f"apply_{key}", on_click=resolve_proposal, args=(msg, True), type="primary")
        col_cancel.button("Hủy", key=f"cancel_{key}", on_click=resolve_proposal, args=(msg, False))
    elif status == "applied":
        (st.success if msg.get("note_level") == "success" else st.warning)(msg.get("note") or "Đã áp dụng.")
    elif status == "stale":
        st.warning(msg.get("note") or "")
    else:
        st.caption("Đã hủy đề xuất này.")


def render_message(msg: dict, key: str, is_last: bool = False) -> None:
    if msg["role"] == "user":
        render_user_message(msg)
        return
    with st.chat_message("assistant"):
        if msg.get("kind") == "correction":
            render_correction_card(msg, key)
        elif msg.get("kind") == "command":
            show = {"success": st.success, "warning": st.warning, "error": st.error}.get(msg.get("level"), st.info)
            show(msg.get("text") or "")
        elif msg.get("kind") == "prompt_proposal":
            render_prompt_proposal(msg, key)
        elif msg.get("kind") == "error":
            st.error(msg.get("text") or "")
            if is_last:
                st.button(
                    "🔁 Gửi lại",
                    key=f"retry_{key}",
                    on_click=queue_retry,
                    disabled=calls_left() == 0,
                    help="Đổi model ở mục Cài đặt (sidebar) rồi bấm để gửi lại tin nhắn trên.",
                )
        else:
            st.markdown(msg.get("text") or "")


def render_welcome() -> None:
    st.markdown(
        "### 👋 Xin chào!\n"
        "Mình là gia sư tiếng Anh AI. Mình có thể **sửa bài viết** (gõ, dán, chụp ảnh hoặc đính kèm file) "
        "và **trả lời câu hỏi** về ngữ pháp, từ vựng, bài tập."
    )
    cols = st.columns(2)
    for i, item in enumerate(SUGGESTIONS):
        cols[i % 2].button(item["label"], key=f"suggest_{i}", on_click=apply_suggestion, args=(i,), width="stretch")
    st.caption(
        "Chọn chế độ ngay trên ô nhập: **💬 Hỏi đáp**, **✍️ Sửa bài**, hoặc **🎯 Luyện tập** "
        "(bài luyện có hướng dẫn: khởi động → luyện tập từng câu → tổng kết). Bấm 📎 để đính kèm ảnh hoặc file. "
        "Gõ `/help` để xem lệnh chỉnh hành vi của gia sư."
    )


def chat_to_markdown(chat: dict) -> str:
    lines = [f"# {chat['title']}", ""]
    for msg in chat["messages"]:
        if msg.get("command"):
            continue
        if msg["role"] == "user":
            mode = MODE_LABELS.get(msg.get("mode"), "")
            lines.append(f"**🧑 Bạn** ({mode}):")
            if msg.get("attachments"):
                lines.append("_Đính kèm: " + ", ".join(a.name for a in msg["attachments"]) + "_")
            lines += ["", msg.get("text") or "", ""]
        elif msg.get("kind") in NOT_FOR_MODEL:
            continue
        elif msg.get("kind") == "correction":
            lines += ["**🤖 Gia sư:**", "", result_to_markdown(msg["result"], msg.get("original", ""), msg.get("hint_only", False)), ""]
        else:
            lines += ["**🤖 Gia sư:**", "", msg.get("text") or "", ""]
    return "\n".join(lines)


# --- Sending -----------------------------------------------------------------------------


def settings_block() -> str:
    return f"<settings>\nrole: {ss.role}\nlevel: {ss.level}\n</settings>"


def build_api_messages(messages: list[dict]) -> list[dict]:
    """Convert chat history into API messages, saving tokens (see DESIGN.md 1.5)."""
    recent = messages[-MAX_CHAT_HISTORY:]
    while recent and recent[0]["role"] != "user":
        recent = recent[1:]
    user_indexes = [i for i, m in enumerate(recent) if m["role"] == "user"]
    last_user = user_indexes[-1] if user_indexes else -1

    api_messages: list[dict] = []
    for i, msg in enumerate(recent):
        if msg.get("kind") in NOT_FOR_MODEL or msg.get("command"):
            continue  # errors and admin commands are shown to the user, never sent to the tutor model
        if msg["role"] == "user":
            is_latest = i == last_user
            content = to_content_blocks(msg.get("attachments") or [], include_binary=is_latest)
            text = msg.get("text") or ""
            if msg.get("mode") == "correct":
                text = f"[Gửi bài để sửa] {text}".strip()
            if is_latest:
                text = f"{settings_block()}\n{text}"
            content.append({"type": "text", "text": text.strip() or "(Xem tệp đính kèm)"})
        elif msg.get("kind") == "correction":
            content = [{"type": "text", "text": summarize_for_history(msg["result"], msg.get("hint_only", False))}]
        else:
            content = [{"type": "text", "text": msg.get("text") or "(trống)"}]

        if api_messages and api_messages[-1]["role"] == msg["role"]:
            api_messages[-1]["content"].extend(content)  # e.g. a user turn whose reply failed
        else:
            api_messages.append({"role": msg["role"], "content": content})
    return api_messages


def make_title(text: str, attachments: list) -> str:
    source = " ".join(text.split()) or (attachments[0].name if attachments else NEW_CHAT_TITLE)
    return source if len(source) <= TITLE_CHARS else source[:TITLE_CHARS].rstrip() + "…"


def finish(notices: list[tuple[str, str]]) -> None:
    ss.flash = notices
    st.rerun()


def handle_command(command, text: str, mode: str, chat_area) -> None:
    """Run /update-prompt, /rules or /help typed in the chat box."""
    if prompt_admin.needs_llm(command) and calls_left() == 0:
        finish([("error", "Đã hết lượt dùng thử trong phiên này.")])
    if len(text) > settings.max_input_chars:
        finish([("error", f"Lệnh dài {len(text)} ký tự, vượt giới hạn {settings.max_input_chars} ký tự.")])
    chat = ss.chats[ss.active_chat_id]
    user_msg = {"role": "user", "mode": mode, "text": text, "attachments": [], "command": True}
    if not chat["messages"]:
        chat["title"] = make_title(text, [])
    chat["messages"].append(user_msg)
    with chat_area:
        render_user_message(user_msg)
        with st.chat_message("assistant"), st.spinner("Đang xử lý lệnh..."):
            try:
                if prompt_admin.needs_llm(command):
                    ss.api_calls += 1
                reply = prompt_admin.run(command, mode, ss.model)
            except LLMError as exc:
                reply = prompt_admin.command_message(exc.message_vi, "error")
    chat["messages"].append(reply)
    finish([])


def handle_submit(text: str, files: list, mode: str, chat_area) -> None:
    text = (text or "").strip()
    notices: list[tuple[str, str]] = []

    command = prompt_admin.parse_command(text) if not files else None
    if command:
        handle_command(command, text, mode, chat_area)
        return

    # 1. Limits: checked before any API call.
    if calls_left() == 0:
        finish([("error", "Đã hết lượt dùng thử trong phiên này.")])
    if not text and not files:
        if mode == "correct":
            finish([("warning", "Hãy dán đoạn văn hoặc đính kèm ảnh/file bài viết.")])
        return
    if len(files) > settings.max_files_per_message:
        finish([("error", f"Mỗi tin nhắn chỉ được đính kèm tối đa {settings.max_files_per_message} file.")])
    if len(text) > settings.max_input_chars:
        finish([("error", f"Tin nhắn dài {len(text)} ký tự, vượt giới hạn {settings.max_input_chars} ký tự. Hãy rút ngắn.")])
    upload_errors = [e for e in (validate_upload(f, settings) for f in files) if e]
    if upload_errors:
        finish([("error", e) for e in upload_errors])

    # 2. Process files; a broken file is reported and skipped.
    attachments = []
    for file in files:
        try:
            att = process_upload(file, settings)
        except AttachmentError as exc:
            notices.append(("error", exc.message_vi))
            continue
        if att.truncated:
            notices.append(("warning", f"File «{att.name}» quá dài, chỉ dùng {settings.max_file_chars} ký tự đầu."))
        attachments.append(att)
    if files and not attachments and (mode == "correct" or not text):
        finish(notices)

    # 3. Decide what to correct.
    essay, task, used = "", "", []
    if mode == "correct":
        if attachments:
            used = attachments[:1]
            if len(attachments) > 1:
                notices.append(("info", f"Chế độ Sửa bài xử lý một bài mỗi lần: chỉ sửa «{used[0].name}»."))
            task = text or ss.task
            if not used[0].is_binary:
                essay = used[0].text or ""
                if len(essay) > settings.max_input_chars:
                    essay = essay[: settings.max_input_chars]
                    notices.append(("warning", f"Bài viết dài, chỉ sửa {settings.max_input_chars} ký tự đầu."))
        else:
            essay, task = text, ss.task

    # 4. Save and draw the user message.
    chat = ss.chats[ss.active_chat_id]
    is_first = not chat["messages"]
    user_msg = {"role": "user", "mode": mode, "text": text, "attachments": attachments}
    if mode == "correct":
        user_msg["correction_input"] = {"essay": essay, "task": task, "used": used}
    chat["messages"].append(user_msg)
    if is_first:
        chat["title"] = make_title(text, attachments)

    with chat_area:
        render_user_message(user_msg)
        respond(chat, user_msg)
    finish(notices)


def respond(chat: dict, user_msg: dict) -> None:
    """Call the AI for the latest user message and append the answer to the chat.

    An API failure (quota, overload, network...) is kept in the chat as an error bubble
    under that message, with a retry button; it does not use up a trial turn.
    """
    with st.chat_message("assistant"):
        ss.api_calls += 1
        try:
            if user_msg.get("mode") in STREAMING_PROMPTS:
                reply = st.write_stream(
                    stream(
                        load_system_prompt(STREAMING_PROMPTS[user_msg["mode"]]),
                        build_api_messages(chat["messages"]),
                        settings.max_tokens_chat,
                        model=ss.model,
                    )
                )
                reply = reply if isinstance(reply, str) else "".join(str(r) for r in reply)
                chat["messages"].append({"role": "assistant", "kind": "text", "text": reply})
            else:
                data = user_msg.get("correction_input") or {"essay": user_msg.get("text") or "", "task": "", "used": []}
                hint_only = hint_only_active()
                with st.spinner("Đang chấm bài..."):
                    result = request_correction(
                        data["essay"], data["used"], data["task"], ss.role, ss.level, hint_only, model=ss.model
                    )
                chat["messages"].append(
                    {
                        "role": "assistant",
                        "kind": "correction",
                        "result": result,
                        "original": data["essay"],
                        "hint_only": hint_only,
                        "user_role": ss.role,
                    }
                )
        except LLMError as exc:
            ss.api_calls -= 1  # a failed call does not count against the trial limit
            chat["messages"].append({"role": "assistant", "kind": "error", "text": exc.message_vi, "model": ss.model})


def queue_retry() -> None:
    """Drop the trailing error bubble and answer the last user message again (with the current model)."""
    messages = ss.chats[ss.active_chat_id]["messages"]
    if messages and messages[-1].get("kind") == "error":
        messages.pop()
        ss.pending_retry = True


# --- Page --------------------------------------------------------------------------------

init_state()
st.html(f"<style>{(Path(__file__).parent / 'styles.css').read_text(encoding='utf-8')}</style>")

# Sidebar
with st.sidebar:
    st.button("＋ Cuộc trò chuyện mới", on_click=new_chat, width="stretch", type="primary")
    st.caption("Trong phiên này")
    for chat_id, chat in reversed(list(ss.chats.items())):
        is_active = chat_id == ss.active_chat_id
        st.button(
            ("● " if is_active else "") + chat["title"],
            key=f"chat_{chat_id}",
            on_click=switch_chat,
            args=(chat_id,),
            width="stretch",
            type="tertiary",
        )
    st.divider()
    st.markdown("**⚙️ Cài đặt**")
    st.radio("Vai trò", list(ROLE_LABELS), format_func=ROLE_LABELS.get, key="role", horizontal=True)
    st.selectbox("Trình độ", LEVELS, format_func=lambda v: "Tự nhận diện" if v == "auto" else v, key="level")
    if settings.mock_llm:
        st.caption("Model: Nội dung mẫu (MOCK_LLM)")
    else:
        st.selectbox(
            "Model AI",
            settings.model_options,
            format_func=lambda m: f"{m} (mặc định)" if m == settings.model else m,
            key="model",
            help="Model đang quá tải hoặc chậm thì chọn model khác. Áp dụng cho tin nhắn tiếp theo.",
        )
    if ss.role == "student":
        st.toggle("Chỉ gợi ý (không đưa đáp án)", key="hint_only")
    st.text_input("Đề bài (tùy chọn, dùng khi Sửa bài)", key="task", placeholder="VD: Write about your hobby")
    active_chat = ss.chats[ss.active_chat_id]
    st.download_button(
        "⬇️ Tải cuộc trò chuyện (.md)",
        data=chat_to_markdown(active_chat),
        file_name="cuoc-tro-chuyen.md",
        mime="text/markdown",
        width="stretch",
        disabled=not active_chat["messages"],
    )
    st.caption(f"Còn **{calls_left()}/{settings.max_calls_per_session}** lượt dùng thử trong phiên này.")
    if settings.feedback_form_url:
        st.link_button("📝 Gửi phản hồi cho nhóm phát triển", settings.feedback_form_url, width="stretch")
    st.caption("Bot là công cụ hỗ trợ học. Giáo viên là người chấm cuối cùng.")

# Chat area
active_chat = ss.chats[ss.active_chat_id]
if settings.mock_llm:
    from mock_llm import MOCK_NOTICE_VI

    st.info(MOCK_NOTICE_VI)
chat_area = st.container()
with chat_area:
    if not active_chat["messages"]:
        welcome = st.empty()
        with welcome.container():
            render_welcome()
    last_index = len(active_chat["messages"]) - 1
    for index, message in enumerate(active_chat["messages"]):
        render_message(message, f"{ss.active_chat_id}_{index}", is_last=index == last_index)
    for level_name, text in ss.flash:
        getattr(st, level_name)(text)
    ss.flash = []

st.segmented_control(
    "Chế độ",
    list(MODE_LABELS),
    format_func=MODE_LABELS.get,
    key="mode",
    required=True,
    label_visibility="collapsed",
)
out_of_calls = calls_left() == 0
if out_of_calls:
    st.warning("Đã hết lượt dùng thử trong phiên này.")
placeholder = PLACEHOLDERS.get(ss.mode, PLACEHOLDERS["chat"])
submission = st.chat_input(
    placeholder,
    key="chat_input",
    accept_file="multiple",
    file_type=SUPPORTED_EXTS,
    disabled=out_of_calls,
)

if submission:
    if not active_chat["messages"]:
        welcome.empty()
    handle_submit(submission.text, list(submission.files), ss.mode or "chat", chat_area)
elif pending := ss.pop("pending_send", None):
    if not active_chat["messages"]:
        welcome.empty()
    handle_submit(pending["text"], [], pending["mode"], chat_area)
elif ss.pop("pending_retry", False):
    messages = active_chat["messages"]
    if messages and messages[-1]["role"] == "user" and calls_left() > 0:
        with chat_area:
            respond(active_chat, messages[-1])
        st.rerun()
