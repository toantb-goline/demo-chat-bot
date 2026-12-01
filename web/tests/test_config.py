import pytest

import config
from config import DEFAULT_MODELS, DEFAULTS, INT_VARS, load_settings

ALL_VARS = ["ANTHROPIC_API_KEY", "GEMINI_API_KEY", *DEFAULTS]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ALL_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults_when_env_empty(tmp_path):
    s = load_settings(tmp_path / "missing.env")
    assert s.provider == "gemini"
    assert s.model == DEFAULT_MODELS["gemini"]
    assert s.app_title == DEFAULTS["APP_TITLE"]
    assert s.effort == DEFAULTS["EFFORT"]
    assert s.feedback_form_url == ""
    assert s.log_level == "INFO"
    for name in INT_VARS:
        assert getattr(s, name.lower()) == int(DEFAULTS[name])
    assert s.env_file_found is False
    assert s.warnings == ()


def test_model_default_follows_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER", "anthropic")
    s = load_settings(tmp_path / "none.env")
    assert s.model == DEFAULT_MODELS["anthropic"]
    assert s.key_var == "ANTHROPIC_API_KEY"


def test_model_of_other_provider_is_replaced(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL", "claude-sonnet-5-5")
    s = load_settings(tmp_path / "none.env")
    assert s.model == DEFAULT_MODELS["gemini"]
    assert any("MODEL" in w for w in s.warnings)


def test_model_options_default_and_custom(tmp_path, monkeypatch):
    from config import DEFAULT_MODEL_OPTIONS

    s = load_settings(tmp_path / "none.env")
    assert s.model_options[0] == DEFAULT_MODELS["gemini"]
    assert list(s.model_options) == DEFAULT_MODEL_OPTIONS["gemini"]

    monkeypatch.setenv("MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("MODEL_OPTIONS", "gemini-4-hydrogen, claude-haiku-5-5 ,gemini-3.5-flash-lite")
    s = load_settings(tmp_path / "none.env")
    assert s.model_options == ("gemini-3.5-flash-lite", "gemini-4-hydrogen")  # default first, wrong provider dropped
    assert any("MODEL_OPTIONS" in w for w in s.warnings)


def test_invalid_provider_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER", "openai")
    s = load_settings(tmp_path / "none.env")
    assert s.provider == "gemini"
    assert any("PROVIDER" in w for w in s.warnings)


def test_env_file_is_read(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "PROVIDER=anthropic\nANTHROPIC_API_KEY=sk-ant-file-1234\nMODEL=claude-haiku-5-5\n", encoding="utf-8"
    )
    s = load_settings(env)
    assert s.env_file_found is True
    assert s.api_key == "sk-ant-file-1234"
    assert s.model == "claude-haiku-5-5"


def test_real_env_overrides_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("MODEL=from-file\nMAX_INPUT_CHARS=100\n", encoding="utf-8")
    monkeypatch.setenv("MODEL", "from-env")
    s = load_settings(env)
    assert s.model == "from-env"
    assert s.max_input_chars == 100


def test_invalid_int_falls_back_to_default(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_INPUT_CHARS", "abc")
    monkeypatch.setenv("MAX_CALLS_PER_SESSION", "-5")
    s = load_settings(tmp_path / "none.env")
    assert s.max_input_chars == 3000
    assert s.max_calls_per_session == 40
    assert any("MAX_INPUT_CHARS" in w for w in s.warnings)
    assert any("MAX_CALLS_PER_SESSION" in w for w in s.warnings)


def test_missing_required_depends_on_provider(tmp_path, monkeypatch):
    assert load_settings(tmp_path / "none.env").missing_required() == ["GEMINI_API_KEY"]
    monkeypatch.setenv("PROVIDER", "anthropic")
    assert load_settings(tmp_path / "none.env").missing_required() == ["ANTHROPIC_API_KEY"]


def test_gemini_key_present_and_masked(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.SECRETSECRETSECRETwxyz")
    s = load_settings(tmp_path / "none.env")
    assert s.missing_required() == []
    assert s.masked_key() == "AQ.…wxyz"
    assert "SECRET" not in s.masked_key()


def test_anthropic_key_masked(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-SECRETSECRETabcd")
    s = load_settings(tmp_path / "none.env")
    assert s.masked_key() == "sk-ant-…abcd"


def test_key_without_prefix_warns_but_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key-xyz")
    s = load_settings(tmp_path / "none.env")
    assert s.anthropic_api_key == "not-a-real-key-xyz"
    assert any("sk-ant-" in w for w in s.warnings)


def test_hint_when_gemini_key_is_under_anthropic_name(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "AQ.ExampleGeminiAuthKey")
    s = load_settings(tmp_path / "none.env")
    assert s.missing_required() == ["GEMINI_API_KEY"]
    assert "GEMINI_API_KEY" in s.missing_key_hint()


@pytest.mark.parametrize(
    "provider, key, expected",
    [
        ("anthropic", "sk-ant-oat01-something-abcd", "OAuth"),
        ("anthropic", "AIzaSyExampleExample", "Gemini"),
        ("anthropic", "AQ.ExampleGeminiAuthKey", "Gemini"),
        ("anthropic", "sk-proj-exampleexample", "OpenAI"),
        ("anthropic", "sk-ant-api03-example-abcd", None),
        ("gemini", "AQ.ExampleGeminiAuthKey", None),
        ("gemini", "AIzaSyExampleExample", None),
        ("gemini", "sk-ant-api03-example-abcd", "Anthropic"),
        ("gemini", "sk-proj-exampleexample", "OpenAI"),
    ],
)
def test_key_problem_detects_wrong_kinds(tmp_path, monkeypatch, provider, key, expected):
    monkeypatch.setenv("PROVIDER", provider)
    monkeypatch.setenv("GEMINI_API_KEY" if provider == "gemini" else "ANTHROPIC_API_KEY", key)
    problem = load_settings(tmp_path / "none.env").key_problem()
    if expected is None:
        assert problem is None
    else:
        assert expected in problem


def test_empty_effort_means_omit(tmp_path, monkeypatch):
    monkeypatch.setenv("EFFORT", "")
    assert load_settings(tmp_path / "none.env").effort == ""
    monkeypatch.setenv("EFFORT", "extreme")
    s = load_settings(tmp_path / "none.env")
    assert s.effort == DEFAULTS["EFFORT"]
    assert s.warnings


def test_mock_llm_does_not_require_key(tmp_path, monkeypatch):
    assert load_settings(tmp_path / "none.env").mock_llm is False
    monkeypatch.setenv("MOCK_LLM", "true")
    s = load_settings(tmp_path / "none.env")
    assert s.mock_llm is True
    assert s.missing_required() == []


def test_get_settings_is_cached_but_follows_changes(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "none.env")
    config.get_settings.cache_clear()
    try:
        first = config.get_settings()
        assert first is config.get_settings()  # unchanged values: same cached object
        monkeypatch.setenv("MODEL", "gemini-3.5-flash-lite")  # e.g. Secrets edited on Streamlit Cloud
        changed = config.get_settings()
        assert changed.model == "gemini-3.5-flash-lite"
        assert changed.model_options[0] == "gemini-3.5-flash-lite"
    finally:
        config.get_settings.cache_clear()


def test_env_file_edits_are_picked_up(tmp_path):
    import os

    env = tmp_path / ".env"
    env.write_text("MODEL=gemini-4-hydrogen\n", encoding="utf-8")
    assert load_settings(env).model == "gemini-4-hydrogen"
    env.write_text("MODEL=gemini-3.5-flash-lite\n", encoding="utf-8")
    stat = env.stat()
    os.utime(env, (stat.st_atime, stat.st_mtime + 5))  # make sure mtime changes
    assert load_settings(env).model == "gemini-3.5-flash-lite"
