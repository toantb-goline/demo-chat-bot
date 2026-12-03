"""One-command configuration health check.

Usage (from repo root): python web/scripts/check_setup.py
Exit code 0 when there is no ❌, 1 otherwise.
"""

from __future__ import annotations

import importlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

OK, WARN, FAIL = "✅", "⚠️ ", "❌"
failures = 0


def report(status: str, message: str) -> None:
    global failures
    if status == FAIL:
        failures += 1
    print(f"{status} {message}")


def main() -> int:
    # 1. Python version
    version = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info >= (3, 11):
        report(OK, f"Python {version}")
    else:
        report(FAIL, f"Python {version} — cần Python 3.11 trở lên.")

    # 2. Dependencies
    missing = []
    for module in ["streamlit", "google.genai", "anthropic", "dotenv", "PIL", "pypdf", "docx"]:
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(module)
    if missing:
        report(FAIL, f"Thiếu thư viện: {', '.join(missing)}. Chạy: pip install -r web/requirements.txt")
        return 1
    report(OK, "Đã cài đủ thư viện")

    from config import ENV_FILE, PROMPTS_DIR, get_settings

    settings = get_settings()

    # 3. .env file
    if settings.env_file_found:
        report(OK, f"Tìm thấy file {ENV_FILE}")
    else:
        report(WARN, "Không có file .env — đang dùng biến môi trường hệ thống.")

    # 4. Required variables and effective limits
    for name in settings.missing_required():
        report(FAIL, f"Thiếu biến bắt buộc {name}. Điền vào .env (local) hoặc Secrets/Environment Variables (deploy).")
    for warning in settings.warnings:
        report(WARN, warning)
    if settings.mock_llm:
        report(WARN, "MOCK_LLM=true: web app trả lời bằng nội dung mẫu, không gọi API. Tắt khi demo thật.")
    if settings.key_problem():
        report(FAIL, settings.key_problem().replace("`", ""))
    elif settings.api_key:
        report(OK, f"{settings.key_var} = {settings.masked_key()}")
    if settings.missing_key_hint():
        report(WARN, settings.missing_key_hint().replace("`", ""))
    report(OK, f"PROVIDER = {settings.provider}, MODEL = {settings.model}, EFFORT = {settings.effort or '(không gửi)'}")
    if settings.github_enabled:
        report(OK, f"Lệnh /update-prompt, /rules lưu lên GitHub: {settings.github_repo}@{settings.github_branch} "
                   f"(token {settings.masked_github_token()})")
    else:
        report(WARN, "Chưa cấu hình GITHUB_TOKEN + GITHUB_REPO: thay đổi từ lệnh /update-prompt, /rules "
                     "trong web chỉ giữ tới khi app khởi động lại.")
    print(
        "   Giới hạn: "
        f"MAX_INPUT_CHARS={settings.max_input_chars}, MAX_CALLS_PER_SESSION={settings.max_calls_per_session}, "
        f"MAX_TOKENS_CORRECTION={settings.max_tokens_correction}, MAX_TOKENS_CHAT={settings.max_tokens_chat}, "
        f"MAX_FILES_PER_MESSAGE={settings.max_files_per_message}, MAX_FILE_MB={settings.max_file_mb}, "
        f"MAX_PDF_PAGES={settings.max_pdf_pages}, MAX_FILE_CHARS={settings.max_file_chars}, "
        f"IMAGE_MAX_EDGE={settings.image_max_edge}"
    )

    # 5. Prompt files
    for name in ["correction_system", "chat_system", "lesson_system"]:
        path = PROMPTS_DIR / f"{name}.md"
        if path.is_file() and path.read_text(encoding="utf-8").strip():
            report(OK, f"Prompt {path.name}")
        else:
            report(FAIL, f"Prompt {path} không tồn tại hoặc rỗng.")

    # 6. Real API call
    if not settings.api_key:
        status = WARN if settings.mock_llm else FAIL
        report(status, f"Bỏ qua gọi thử API vì thiếu {settings.key_var}.")
    elif settings.key_problem():
        report(FAIL, "Bỏ qua gọi thử API vì key không đúng loại.")
    else:
        from llm_client import LLMError, complete

        start = time.perf_counter()
        try:
            reply = complete("Reply with OK", [{"role": "user", "content": "Reply with OK"}], max_tokens=64)
        except LLMError as exc:
            report(FAIL, f"Gọi API thất bại: {exc.message_vi}")
        else:
            elapsed = time.perf_counter() - start
            report(OK, f"Gọi API thành công ({elapsed:.1f}s), model trả lời: {reply.strip()[:40]!r}")

    print()
    print("Kết quả: " + ("có lỗi cần sửa." if failures else "cấu hình sẵn sàng."))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
