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

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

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
PROVIDERS = ["gemini", "anthropic"]
DEFAULT_MODELS = {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-sonnet-5-5"}
DEFAULT_MODEL_OPTIONS = {
    "gemini": ["gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-carbon"],
    "anthropic": ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"],
}
KEY_VARS = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
GEMINI_KEY_PREFIXES = ("AIza", "AQ.")  # classic Google API key / auth key (default since 2026-05)

DEFAULTS: dict[str, str] = {
    "PROVIDER": "gemini",
    "MODEL": "",  # empty = DEFAULT_MODELS[PROVIDER]
    "MODEL_OPTIONS": "",  # comma-separated; empty = DEFAULT_MODEL_OPTIONS[PROVIDER]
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
    # Persist /update-prompt and /rules changes made in the web chat by committing to GitHub.
    "GITHUB_REPO": "",  # "owner/name"; empty = changes live only in memory until the app restarts
    "GITHUB_BRANCH": "main",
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
    provider: str  # "gemini" | "anthropic"
    gemini_api_key: str
    anthropic_api_key: str
    model: str  # default model; users can pick another one from model_options
    effort: str  # empty string = do not send effort / thinking level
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
    model_options: tuple[str, ...] = ()  # models selectable in the UI; always starts with `model`
    mock_llm: bool = False  # UI testing without an API key: canned answers, no API calls
    github_token: str = ""  # never log; see masked_github_token()
    github_repo: str = ""
    github_branch: str = "main"
    env_file_found: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def github_enabled(self) -> bool:
        return bool(self.github_token and self.github_repo)

    def masked_github_token(self) -> str:
        return f"…{self.github_token[-4:]}" if self.github_token else "(chưa đặt)"

    @property
    def key_var(self) -> str:
        """Name of the env variable holding the key for the active provider."""
        return KEY_VARS[self.provider]

    @property
    def api_key(self) -> str:
        return self.gemini_api_key if self.provider == "gemini" else self.anthropic_api_key

    def missing_required(self) -> list[str]:
        """Variables the web app cannot run without. MOCK_LLM=true needs no key."""
        if not self.api_key and not self.mock_llm:
            return [self.key_var]
        return []

    def masked_key(self) -> str:
        """Return the active API key with only the last 4 characters visible."""
        key = self.api_key
        if not key:
            return "(chưa đặt)"
        if len(key) <= 12:
            return "…" + key[-2:]
        prefix = next((p for p in ("sk-ant-", *GEMINI_KEY_PREFIXES) if key.startswith(p)), "")
        return f"{prefix}…{key[-4:]}"

    def missing_key_hint(self) -> str | None:
        """Hint when the key was put under the other provider's variable name."""
        if self.provider == "gemini" and self.anthropic_api_key.startswith(GEMINI_KEY_PREFIXES):
            return "Key Gemini đang nằm ở biến `ANTHROPIC_API_KEY`. Đổi tên biến thành `GEMINI_API_KEY`."
        if self.provider == "anthropic" and self.gemini_api_key.startswith("sk-ant-api"):
            return "Key Anthropic đang nằm ở biến `GEMINI_API_KEY`. Đổi tên biến thành `ANTHROPIC_API_KEY`."
        return None

    def key_problem(self) -> str | None:
        """Vietnamese message when the key clearly belongs to another service, else None."""
        key = self.api_key
        var = f"`{self.key_var}`"
        if not key or self.mock_llm:
            return None
        if self.provider == "gemini":
            studio = "Tạo key tại https://aistudio.google.com/apikey."
            if key.startswith("sk-ant-"):
                return f"{var} đang là key Anthropic. Dùng `PROVIDER=anthropic` và biến `ANTHROPIC_API_KEY`, hoặc {studio}"
            if key.startswith("sk-"):
                return f"{var} đang là key OpenAI, app không hỗ trợ. {studio}"
            return None
        console = "Tạo API key trên Anthropic Console (console.anthropic.com), key bắt đầu bằng `sk-ant-api`."
        if key.startswith("sk-ant-oat"):
            return (
                f"{var} đang là OAuth token của gói Claude (`claude setup-token`). "
                "Token này không dùng được cho app phục vụ người khác. " + console
            )
        if key.startswith(GEMINI_KEY_PREFIXES):
            return f"{var} đang là key Gemini. Dùng `PROVIDER=gemini` và biến `GEMINI_API_KEY`, hoặc " + console
        if key.startswith("sk-") and not key.startswith("sk-ant-"):
            return f"{var} đang là key OpenAI, app không hỗ trợ. " + console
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


CONFIG_VARS = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GITHUB_TOKEN", *DEFAULTS)
RawValues = tuple[tuple[str, "str | None"], ...]


@functools.lru_cache(maxsize=4)
def _read_env_file(path: str, mtime: float) -> dict[str, str | None]:
    """Parse .env once per modification time."""
    try:
        return dict(dotenv_values(path, encoding="utf-8"))
    except Exception as exc:  # unreadable .env should not crash the app
        logger.warning("Cannot read %s: %s", path, exc)
        return {}


def _collect(env_file: Path | None) -> tuple[RawValues, bool]:
    """Raw value of every config variable (None = unset), following the priority order."""
    env_file_found = bool(env_file and env_file.is_file())
    file_values = _read_env_file(str(env_file), env_file.stat().st_mtime) if env_file_found else {}
    return tuple((name, _lookup(name, file_values)) for name in CONFIG_VARS), env_file_found


def load_settings(env_file: Path | None = ENV_FILE) -> Settings:
    """Build Settings from the environment. Never raises for bad values."""
    return _build(*_collect(env_file))


def _build(raw_values: RawValues, env_file_found: bool) -> Settings:
    raw_map = dict(raw_values)
    warnings: list[str] = []

    def text(name: str) -> str:
        value = (raw_map.get(name) or "").strip()
        return value or DEFAULTS.get(name, "")

    def integer(name: str) -> int:
        raw = (raw_map.get(name) or "").strip()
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

    provider = text("PROVIDER").lower()
    if provider not in PROVIDERS:
        warnings.append(f"PROVIDER={provider!r} không hợp lệ (chọn {', '.join(PROVIDERS)}), dùng {DEFAULTS['PROVIDER']}.")
        provider = DEFAULTS["PROVIDER"]

    anthropic_key = (raw_map.get("ANTHROPIC_API_KEY") or "").strip()
    gemini_key = (raw_map.get("GEMINI_API_KEY") or "").strip()
    if provider == "anthropic" and anthropic_key and not anthropic_key.startswith(("sk-", *GEMINI_KEY_PREFIXES)):
        warnings.append("ANTHROPIC_API_KEY không bắt đầu bằng 'sk-ant-'. Kiểm tra lại key.")

    # EFFORT: an explicitly empty value means "do not send effort".
    raw_effort = raw_map.get("EFFORT")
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

    model = text("MODEL") or DEFAULT_MODELS[provider]
    other_prefix = "claude" if provider == "gemini" else "gemini"
    if model.lower().startswith(other_prefix):
        warnings.append(
            f"MODEL={model!r} không thuộc nhà cung cấp {provider}, dùng mặc định {DEFAULT_MODELS[provider]}."
        )
        model = DEFAULT_MODELS[provider]

    raw_options = [m.strip() for m in text("MODEL_OPTIONS").split(",") if m.strip()]
    options = [m for m in raw_options if not m.lower().startswith(other_prefix)]
    if len(options) < len(raw_options):
        warnings.append(f"MODEL_OPTIONS có model không thuộc nhà cung cấp {provider}, đã bỏ qua.")
    options = options or DEFAULT_MODEL_OPTIONS[provider]
    model_options = tuple(dict.fromkeys([model, *options]))  # default first, no duplicates

    github_repo = text("GITHUB_REPO").strip("/")
    if github_repo and github_repo.count("/") != 1:
        warnings.append(f"GITHUB_REPO={github_repo!r} phải có dạng owner/tên-repo. Bỏ qua lưu lên GitHub.")
        github_repo = ""

    log_level = text("LOG_LEVEL").upper()
    if log_level not in LOG_LEVELS:
        warnings.append(f"LOG_LEVEL={log_level!r} không hợp lệ, dùng INFO.")
        log_level = "INFO"

    ints = {name: integer(name) for name in INT_VARS}

    return Settings(
        provider=provider,
        gemini_api_key=gemini_key,
        anthropic_api_key=anthropic_key,
        model=model,
        model_options=model_options,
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
        github_token=(raw_map.get("GITHUB_TOKEN") or "").strip(),
        github_repo=github_repo,
        github_branch=text("GITHUB_BRANCH"),
        env_file_found=env_file_found,
        warnings=tuple(warnings),
    )


def _setup_logging(settings: Settings) -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("tutor").setLevel(settings.log_level)


@functools.lru_cache(maxsize=8)
def _settings_for(raw_values: RawValues, env_file_found: bool) -> Settings:
    settings = _build(raw_values, env_file_found)
    _setup_logging(settings)
    for message in settings.warnings:
        logger.warning(message)
    return settings


def get_settings() -> Settings:
    """Current settings. Re-read on every call (cheap) so edits to Secrets, env or .env
    apply without restarting the app; unchanged values return the same cached object."""
    return _settings_for(*_collect(ENV_FILE))


get_settings.cache_clear = _settings_for.cache_clear  # type: ignore[attr-defined]
