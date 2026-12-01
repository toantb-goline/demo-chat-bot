import pytest

import config
from config import DEFAULTS, INT_VARS, load_settings

ALL_VARS = ["ANTHROPIC_API_KEY", *DEFAULTS]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ALL_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults_when_env_empty(tmp_path):
    s = load_settings(tmp_path / "missing.env")
    assert s.model == DEFAULTS["MODEL"]
    assert s.app_title == DEFAULTS["APP_TITLE"]
    assert s.effort == DEFAULTS["EFFORT"]
    assert s.feedback_form_url == ""
    assert s.log_level == "INFO"
    for name in INT_VARS:
        assert getattr(s, name.lower()) == int(DEFAULTS[name])
    assert s.env_file_found is False
    assert s.warnings == ()


def test_env_file_is_read(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-ant-file-1234\nMODEL=claude-haiku-5-5\n", encoding="utf-8")
    s = load_settings(env)
    assert s.env_file_found is True
    assert s.anthropic_api_key == "sk-ant-file-1234"
    assert s.model == "claude-haiku-5-5"


def test_real_env_overrides_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("MODEL=from-file\nMAX_INPUT_CHARS=100\n", encoding="utf-8")
    monkeypatch.setenv("MODEL", "from-env")
    s = load_settings(env)
    assert s.model == "from-env"
    assert s.max_input_chars == 100


def test_invalid_int_falls_back_to_default(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("MAX_INPUT_CHARS", "abc")
    monkeypatch.setenv("MAX_CALLS_PER_SESSION", "-5")
    s = load_settings(tmp_path / "none.env")
    assert s.max_input_chars == 3000
    assert s.max_calls_per_session == 40
    assert any("MAX_INPUT_CHARS" in w for w in s.warnings)
    assert any("MAX_CALLS_PER_SESSION" in w for w in s.warnings)


def test_missing_required(tmp_path):
    s = load_settings(tmp_path / "none.env")
    assert s.missing_required() == ["ANTHROPIC_API_KEY"]


def test_key_present_and_masked(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-SECRETSECRETabcd")
    s = load_settings(tmp_path / "none.env")
    assert s.missing_required() == []
    masked = s.masked_key()
    assert masked == "sk-ant-…abcd"
    assert "SECRET" not in masked


def test_key_without_prefix_warns_but_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key-xyz")
    s = load_settings(tmp_path / "none.env")
    assert s.anthropic_api_key == "not-a-real-key-xyz"
    assert any("sk-ant-" in w for w in s.warnings)


@pytest.mark.parametrize(
    "key, expected",
    [
        ("sk-ant-oat01-something-abcd", "OAuth"),
        ("AIzaSyExampleExample", "Gemini"),
        ("AQ.ExampleGeminiAuthKey", "Gemini"),
        ("sk-proj-exampleexample", "OpenAI"),
        ("sk-ant-api03-example-abcd", None),
    ],
)
def test_key_problem_detects_wrong_kinds(tmp_path, monkeypatch, key, expected):
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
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


def test_get_settings_is_cached(monkeypatch):
    config.get_settings.cache_clear()
    try:
        assert config.get_settings() is config.get_settings()
    finally:
        config.get_settings.cache_clear()
