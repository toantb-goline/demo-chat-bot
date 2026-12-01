"""Application configuration.

This is the ONLY module allowed to read os.environ or st.secrets.
Priority: real environment variables > .env file at repo root > st.secrets > defaults.
"""

from __future__ import annotations

import functools
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
ENV_FILE = ROOT_DIR / ".env"
PROMPTS_DIR = WEB_DIR / "prompts"
SAMPLES_DIR = WEB_DIR / "samples"
RESULTS_DIR = WEB_DIR / "results"
DOCS_ADDON_DIR = ROOT_DIR / "docs-addon"

logger = logging.getLogger("tutor.config")

# --- Constants that are not configurable -------------------------------------------------

LEVELS = ["auto", "A1", "A2", "B1", "B2", "C1"]
ERROR_TYPES = ["grammar", "vocabulary", "spelling", "punctuation", "word_order", "coherence"]
ERROR_COLORS = {
    "grammar": "#f9d6d5",
    "vocabulary": "#fde9c4",
    "spelling": "#d5e8f9",
    "punctuation": "#e3d5f9",
    "word_order": "#d5f9e3",
    "coherence": "#eeeeee",
}
ERROR_LABELS_VI = {
    "grammar": "Ngữ pháp",
    "vocabulary": "Từ vựng",
    "spelling": "Chính tả",
    "punctuation": "Dấu câu",
    "word_order": "Trật tự từ",
    "coherence": "Mạch lạc",
}
MAX_CHAT_HISTORY = 20
EFFORT_LEVELS = ["low", "medium", "high", "xhigh", "max"]
LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

REQUIRED_VARS = ["ANTHROPIC_API_KEY"]

# Defaults for optional variables (string values, parsed below).
DEFAULTS: dict[str, str] = {
    "MODEL": "claude-sonnet-5-5",
    "EFFORT": "low",
    "APP_TITLE": "Gia sư tiếng Anh AI (Demo)",
    "MAX_INPUT_CHARS": "3000",
    "MAX_CALLS_PER_SESSION": "40",
    "MAX_TOKENS_CORRECTION": "4000",
    "MAX_TOKENS_CHAT": "1500",
    "MAX_FILES_PER_MESSAGE": "3",
    "MAX_FILE_MB": "10",
    "MAX_PDF_PAGES": "10",
    "MAX_FILE_CHARS": "10000",
    "IMAGE_MAX_EDGE": "1568",
    "FEEDBACK_FORM_URL": "",
    "LOG_LEVEL": "INFO",
    "PORT": "8501",
    "MOCK_LLM": "false",
}
TRUE_VALUES = {"1", "true", "yes", "on"}

INT_VARS = [
    "MAX_INPUT_CHARS",
    "MAX_CALLS_PER_SESSION",
    "MAX_TOKENS_CORRECTION",
    "MAX_TOKENS_CHAT",
    "MAX_FILES_PER_MESSAGE",
    "MAX_FILE_MB",
    "MAX_PDF_PAGES",
    "MAX_FILE_CHARS",
    "IMAGE_MAX_EDGE",
    "PORT",
]


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str
    model: str
    effort: str  # empty string = do not send output_config.effort
    app_title: str
    max_input_chars: int
    max_calls_per_session: int
    max_tokens_correction: int
    max_tokens_chat: int
    max_files_per_message: int
    max_file_mb: int
    max_pdf_pages: int
    max_file_chars: int
    image_max_edge: int
    feedback_form_url: str
    log_level: str
    port: int
    mock_llm: bool = False  # UI testing without an API key: canned answers, no API calls
    env_file_found: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def missing_required(self) -> list[str]:
        """Variables the web app cannot run without. MOCK_LLM=true needs no key."""
        missing = []
        if not self.anthropic_api_key and not self.mock_llm:
            missing.append("ANTHROPIC_API_KEY")
        return missing

    def masked_key(self) -> str:
        """Return the API key with only the last 4 characters visible."""
        key = self.anthropic_api_key
        if not key:
            return "(chưa đặt)"
        if len(key) <= 12:
            return "…" + key[-2:]
        prefix = "sk-ant-" if key.startswith("sk-ant-") else ""
        return f"{prefix}…{key[-4:]}"

    def key_problem(self) -> str | None:
        """Vietnamese message when the key is clearly not an Anthropic API key, else None."""
        key = self.anthropic_api_key
        console = "Tạo API key trên Anthropic Console (console.anthropic.com), key bắt đầu bằng `sk-ant-api`."
        if not key or self.mock_llm:
            return None
        if key.startswith("sk-ant-oat"):
            return (
                "`ANTHROPIC_API_KEY` đang là OAuth token của gói Claude (`claude setup-token`). "
                "Token này không dùng được cho app phục vụ người khác. " + console
            )
        if key.startswith(("AIza", "AQ.")):  # Google API key / newer Gemini auth key
            return "`ANTHROPIC_API_KEY` đang là key Gemini (Google). App chỉ dùng key Anthropic. " + console
        if key.startswith("sk-") and not key.startswith("sk-ant-"):
            return "`ANTHROPIC_API_KEY` đang là key OpenAI. App chỉ dùng key Anthropic. " + console
        return None

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024


def _read_streamlit_secret(name: str) -> str | None:
    """Read a root-level key from st.secrets, only when running inside Streamlit."""
    st = sys.modules.get("streamlit")
    if st is None:
        return None
    try:
        from streamlit import runtime

        if not runtime.exists():
            return None
        value = st.secrets.get(name)
    except Exception:  # no secrets.toml, parse error, etc.
        return None
    return None if value is None else str(value)


def _lookup(name: str, file_values: dict[str, str | None]) -> str | None:
    """Return the raw value of a variable following the priority order, or None if unset."""
    if name in os.environ:
        return os.environ[name]
    if file_values.get(name) is not None:
        return file_values[name]
    return _read_streamlit_secret(name)


def load_settings(env_file: Path | None = ENV_FILE) -> Settings:
    """Build Settings from the environment. Never raises for bad values."""
    env_file_found = bool(env_file and env_file.is_file())
    file_values: dict[str, str | None] = {}
    if env_file_found:
        try:
            file_values = dict(dotenv_values(env_file, encoding="utf-8"))
        except Exception as exc:  # unreadable .env should not crash the app
            logger.warning("Cannot read %s: %s", env_file, exc)

    warnings: list[str] = []

    def text(name: str) -> str:
        raw = _lookup(name, file_values)
        value = (raw or "").strip()
        return value or DEFAULTS.get(name, "")

    def integer(name: str) -> int:
        raw = (_lookup(name, file_values) or "").strip()
        default = int(DEFAULTS[name])
        if not raw:
            return default
        try:
            value = int(raw)
        except ValueError:
            warnings.append(f"{name}={raw!r} không phải số nguyên, dùng mặc định {default}.")
            return default
        if value <= 0:
            warnings.append(f"{name}={raw!r} phải lớn hơn 0, dùng mặc định {default}.")
            return default
        return value

    api_key = (_lookup("ANTHROPIC_API_KEY", file_values) or "").strip()
    if api_key and not api_key.startswith(("sk-ant-", "sk-", "AIza", "AQ.")):  # known wrong kinds: key_problem()
        warnings.append("ANTHROPIC_API_KEY không bắt đầu bằng 'sk-ant-'. Kiểm tra lại key.")

    # EFFORT: an explicitly empty value means "do not send effort".
    raw_effort = _lookup("EFFORT", file_values)
    if raw_effort is None:
        effort = DEFAULTS["EFFORT"]
    else:
        effort = raw_effort.strip().lower()
        if effort and effort not in EFFORT_LEVELS:
            warnings.append(
                f"EFFORT={raw_effort!r} không hợp lệ (chọn {', '.join(EFFORT_LEVELS)} hoặc để trống), "
                f"dùng mặc định {DEFAULTS['EFFORT']}."
            )
            effort = DEFAULTS["EFFORT"]

    log_level = text("LOG_LEVEL").upper()
    if log_level not in LOG_LEVELS:
        warnings.append(f"LOG_LEVEL={log_level!r} không hợp lệ, dùng INFO.")
        log_level = "INFO"

    ints = {name: integer(name) for name in INT_VARS}

    return Settings(
        anthropic_api_key=api_key,
        model=text("MODEL"),
        effort=effort,
        app_title=text("APP_TITLE"),
        max_input_chars=ints["MAX_INPUT_CHARS"],
        max_calls_per_session=ints["MAX_CALLS_PER_SESSION"],
        max_tokens_correction=ints["MAX_TOKENS_CORRECTION"],
        max_tokens_chat=ints["MAX_TOKENS_CHAT"],
        max_files_per_message=ints["MAX_FILES_PER_MESSAGE"],
        max_file_mb=ints["MAX_FILE_MB"],
        max_pdf_pages=ints["MAX_PDF_PAGES"],
        max_file_chars=ints["MAX_FILE_CHARS"],
        image_max_edge=ints["IMAGE_MAX_EDGE"],
        feedback_form_url=text("FEEDBACK_FORM_URL"),
        log_level=log_level,
        port=ints["PORT"],
        mock_llm=text("MOCK_LLM").lower() in TRUE_VALUES,
        env_file_found=env_file_found,
        warnings=tuple(warnings),
    )


def _setup_logging(settings: Settings) -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("tutor").setLevel(settings.log_level)


@functools.lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = load_settings()
    _setup_logging(settings)
    for message in settings.warnings:
        logger.warning(message)
    return settings
