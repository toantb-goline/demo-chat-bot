"""Generate docs-addon/Prompt.js and docs-addon/Config.js from web/prompts and .env.

Usage (from repo root):
    python web/scripts/build_addon.py          # generate files only
    python web/scripts/build_addon.py --push   # generate, then run `clasp push`
    python web/scripts/build_addon.py --prompt-only   # only regenerate Prompt.js (no key needed)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import DOCS_ADDON_DIR, ROOT_DIR, get_settings  # noqa: E402
from llm_client import load_system_prompt  # noqa: E402

SETUP_HINT = (
    "Xem DESIGN.md mục 2.1: cài Node.js, `npm install -g @google/clasp`, `clasp login`, "
    "rồi trong docs-addon/ chạy `clasp create --type docs --title \"English Tutor Demo\"`."
)


def js_template_literal(text: str) -> str:
    return text.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${")


def build_prompt_js() -> str:
    return (
        "// AUTO-GENERATED from web/prompts by web/scripts/build_addon.py. Do not edit by hand.\n"
        f"const CORRECTION_SYSTEM_PROMPT = `{js_template_literal(load_system_prompt('correction_system'))}`;\n"
        f"const CHAT_SYSTEM_PROMPT = `{js_template_literal(load_system_prompt('chat_system'))}`;\n"
    )


def build_config_js(settings) -> str:
    values = {
        "PROVIDER": settings.provider,
        "GEMINI_API_KEY": settings.gemini_api_key if settings.provider == "gemini" else "",
        "ANTHROPIC_API_KEY": settings.anthropic_api_key if settings.provider == "anthropic" else "",
        "MODEL": settings.model,
        "EFFORT": settings.effort,
        "MAX_INPUT_CHARS": settings.max_input_chars,
        "MAX_TOKENS_CORRECTION": settings.max_tokens_correction,
        "MAX_TOKENS_CHAT": settings.max_tokens_chat,
    }
    body = json.dumps(values, ensure_ascii=False, indent=2)
    return (
        "// AUTO-GENERATED from .env by web/scripts/build_addon.py. Do not edit or commit.\n"
        f"const CONFIG = {body};\n"
    )


def push() -> int:
    clasp = shutil.which("clasp")
    if not clasp:
        print("❌ Không tìm thấy lệnh `clasp`. " + SETUP_HINT)
        return 1
    if not (DOCS_ADDON_DIR / ".clasp.json").is_file():
        print("❌ Chưa có docs-addon/.clasp.json. " + SETUP_HINT)
        return 1
    print("→ Đang chạy `clasp push --force` trong docs-addon/ ...")
    result = subprocess.run([clasp, "push", "--force"], cwd=DOCS_ADDON_DIR)
    if result.returncode != 0:
        print("❌ `clasp push` thất bại. Thử `clasp login` lại, và kiểm tra Apps Script API đã bật.")
        return 1
    print("✅ Đã đẩy lên Google. Tải lại Google Doc để thấy menu English Tutor.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--push", action="store_true", help="run `clasp push` after generating files")
    parser.add_argument("--prompt-only", action="store_true", help="only regenerate Prompt.js (committed file)")
    args = parser.parse_args()

    prompt_path = DOCS_ADDON_DIR / "Prompt.js"
    if args.prompt_only:
        prompt_path.write_text(build_prompt_js(), encoding="utf-8", newline="\n")
        print(f"✅ Đã sinh {prompt_path.relative_to(ROOT_DIR)}")
        return 0

    settings = get_settings()
    if not settings.api_key:  # the add-on has no mock mode
        print(f"❌ Thiếu {settings.key_var}. Điền vào file .env ở thư mục gốc rồi chạy lại.")
        return 1
    if settings.key_problem():
        print("❌ " + settings.key_problem().replace("`", ""))
        return 1

    config_path = DOCS_ADDON_DIR / "Config.js"
    prompt_path.write_text(build_prompt_js(), encoding="utf-8", newline="\n")
    config_path.write_text(build_config_js(settings), encoding="utf-8", newline="\n")

    print(f"✅ Đã sinh {prompt_path.relative_to(ROOT_DIR)}")
    print(f"✅ Đã sinh {config_path.relative_to(ROOT_DIR)} (không commit file này)")
    print(f"   Provider: {settings.provider} · Key: {settings.masked_key()} · Model: {settings.model} · Effort: {settings.effort or '(không gửi)'}")

    return push() if args.push else 0


if __name__ == "__main__":
    sys.exit(main())
