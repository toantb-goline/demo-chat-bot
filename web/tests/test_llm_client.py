"""Provider adapters: message conversion, response parsing and error mapping. No network."""

import base64
from types import SimpleNamespace

import pytest
from google.genai import errors, types

import llm_client
from config import load_settings


@pytest.fixture
def gemini_settings(monkeypatch, tmp_path):
    for name in ["PROVIDER", "MODEL", "EFFORT", "MOCK_LLM"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.test-key")
    settings = load_settings(tmp_path / "none.env")
    monkeypatch.setattr(llm_client, "get_settings", lambda: settings)
    return settings


def test_gemini_contents_conversion():
    data = base64.b64encode(b"\xff\xd8jpeg").decode()
    messages = [
        {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
            {"type": "text", "text": "Read this"},
        ]},
        {"role": "assistant", "content": [{"type": "text", "text": "It says hi."}]},
        {"role": "user", "content": "Thanks"},
    ]
    contents = llm_client._gemini_contents(messages)
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert contents[0].parts[0].inline_data.mime_type == "image/jpeg"
    assert contents[0].parts[0].inline_data.data == b"\xff\xd8jpeg"
    assert contents[0].parts[1].text == "Read this"
    assert contents[2].parts[0].text == "Thanks"


def test_gemini_config_effort_and_json(gemini_settings):
    config = llm_client._gemini_config("SYS", 4000, json_mode=True)
    assert config.system_instruction == "SYS"
    assert config.max_output_tokens == 4000
    assert config.response_mime_type == "application/json"
    assert config.thinking_config.thinking_level == types.ThinkingLevel.LOW


def response(parts, finish="STOP", block=None):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts), finish_reason=finish)],
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=block) if block else None,
    )


def fake_client(monkeypatch, result=None, exc=None, chunks=None):
    def generate_content(**kwargs):
        if exc:
            raise exc
        return result

    def generate_content_stream(**kwargs):
        if exc:
            raise exc
        return iter(chunks)

    client = SimpleNamespace(models=SimpleNamespace(
        generate_content=generate_content, generate_content_stream=generate_content_stream))
    monkeypatch.setattr(llm_client, "get_gemini_client", lambda: client)


def test_gemini_complete_skips_thoughts(gemini_settings, monkeypatch):
    fake_client(monkeypatch, result=response([types.Part(text="thinking...", thought=True), types.Part(text="OK")]))
    assert llm_client.complete("sys", [{"role": "user", "content": "hi"}], 100) == "OK"


def test_gemini_complete_safety_block(gemini_settings, monkeypatch):
    fake_client(monkeypatch, result=response([], finish="SAFETY"))
    with pytest.raises(llm_client.LLMError, match="từ chối"):
        llm_client.complete("sys", [{"role": "user", "content": "hi"}], 100)


def test_gemini_stream_yields_text_and_truncation_note(gemini_settings, monkeypatch):
    chunks = [response([types.Part(text="Hello ")], finish=None), response([types.Part(text="world")], finish="MAX_TOKENS")]
    fake_client(monkeypatch, chunks=chunks)
    out = "".join(llm_client.stream("sys", [{"role": "user", "content": "hi"}], 100))
    assert out.startswith("Hello world")
    assert "bị cắt" in out


@pytest.mark.parametrize(
    "code, body, expected",
    [
        (400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                         "status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}, "API key không hợp lệ"),
        (401, {"error": {"code": 401, "message": "unauthenticated", "status": "UNAUTHENTICATED"}}, "API key không hợp lệ"),
        (403, {"error": {"code": 403, "message": "denied", "status": "PERMISSION_DENIED"}}, "không có quyền"),
        (404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}}, "Không tìm thấy model"),
        (429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}, "hết lưu lượng"),
        (500, {"error": {"code": 500, "message": "boom", "status": "INTERNAL"}}, "mã 500"),
        (503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}}, "chuyển sang model khác"),
    ],
)
def test_gemini_error_mapping(gemini_settings, monkeypatch, code, body, expected):
    cls = errors.ClientError if code < 500 else errors.ServerError
    fake_client(monkeypatch, exc=cls(code, body))
    with pytest.raises(llm_client.LLMError) as info:
        llm_client.complete("sys", [{"role": "user", "content": "hi"}], 100)
    assert expected in info.value.message_vi


def test_gemini_connection_error(gemini_settings, monkeypatch):
    fake_client(monkeypatch, exc=ConnectionError("offline"))
    with pytest.raises(llm_client.LLMError, match="kết nối"):
        llm_client.complete("sys", [{"role": "user", "content": "hi"}], 100)


def test_teacher_rules_are_appended_to_system_prompts(monkeypatch, tmp_path):
    (tmp_path / "chat_system.md").write_text("BASE PROMPT", encoding="utf-8")
    rules = tmp_path / "rules.md"
    rules.write_text("# Teacher rules\n\n<!--\n- commented example, ignored\n-->\n", encoding="utf-8")
    monkeypatch.setattr(llm_client, "PROMPTS_DIR", tmp_path)
    assert llm_client.load_system_prompt("chat_system") == "BASE PROMPT"  # no rules yet

    rules.write_text("# Teacher rules\n\n- Always praise effort first.\n- Use British spelling.\n", encoding="utf-8")
    import os
    stat = rules.stat()
    os.utime(rules, (stat.st_atime, stat.st_mtime + 5))
    prompt = llm_client.load_system_prompt("chat_system")
    assert prompt.startswith("BASE PROMPT\n\nADDITIONAL RULES FROM TEACHERS")
    assert prompt.endswith("- Always praise effort first.\n- Use British spelling.")


def test_real_prompt_files_exist_and_rules_parse():
    for name in ["correction_system", "chat_system", "lesson_system"]:
        assert llm_client.load_prompt(name)
    assert isinstance(llm_client.load_rules(), list)
