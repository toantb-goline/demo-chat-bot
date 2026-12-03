"""UI flow tests with Streamlit's AppTest. The LLM is mocked, so no API key is needed."""
import json

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.errors import AppTestError

import config
import correction
import llm_client
import prompt_admin
from config import DEFAULTS, load_settings

APP = str(Path(__file__).resolve().parents[1] / "app.py")

FAKE_RESULT = {
    "transcribed_text": None,
    "corrected_text": "My favourite hobby is playing football.",
    "errors": [
        {"original": "is play", "correction": "is playing", "type": "grammar",
         "explanation_vi": "Sau 'is' cần V-ing.", "hint_vi": "Xem lại dạng động từ.", "example": "My hobby is reading."}
    ],
    "suggestions": [],
    "overall_feedback_vi": "Bài khá tốt.",
    "estimated_level": "A2",
    "teacher": None,
}


@pytest.fixture
def use_env(monkeypatch, tmp_path):
    """Patch settings everywhere with the given env values (no real .env is read)."""

    def apply(**env):
        for name in ["ANTHROPIC_API_KEY", "GEMINI_API_KEY", *DEFAULTS]:
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        settings = load_settings(tmp_path / "none.env")
        for module in (config, llm_client, correction, prompt_admin):
            monkeypatch.setattr(module, "get_settings", lambda: settings)
        return settings

    return apply


@pytest.fixture
def fake_llm(monkeypatch):
    calls = {"stream": [], "complete": []}

    def fake_stream(system, messages, max_tokens, model=None):
        calls["stream"].append(messages)
        yield "Câu trả lời "
        yield f"số {len(calls['stream'])}"

    def fake_complete(system, messages, max_tokens, model=None, **kwargs):
        import json

        calls["complete"].append(messages)
        return json.dumps(FAKE_RESULT)

    monkeypatch.setattr(llm_client, "stream", fake_stream)
    monkeypatch.setattr(correction, "complete", fake_complete)
    return calls


def run_app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def test_missing_key_shows_vietnamese_error(use_env):
    use_env()
    at = run_app()
    assert not at.exception
    assert len(at.error) == 1
    assert "GEMINI_API_KEY" in at.error[0].value
    assert len(at.chat_input) == 0


def test_wrong_key_kind_is_blocked_with_clear_message(use_env, fake_llm):
    use_env(GEMINI_API_KEY="sk-ant-api03-example")
    at = run_app()
    assert not at.exception
    assert "key Anthropic" in at.error[0].value
    assert len(at.chat_input) == 0


def test_welcome_screen_and_suggestion_prefills(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    at = run_app()
    assert not at.exception
    assert any("Xin chào" in m.value for m in at.markdown)
    at.button(key="suggest_3").click().run()
    assert at.session_state["mode"] == "correct"
    assert at.session_state["role"] == "teacher"


def test_chat_keeps_context_and_counts_calls(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    at = run_app()
    at.chat_input[0].set_value("Present perfect là gì?").run()
    at.chat_input[0].set_value("Cho ví dụ nữa").run()
    assert not at.exception
    second = fake_llm["stream"][1]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert "<settings>" in second[-1]["content"][-1]["text"]
    assert "<settings>" not in second[0]["content"][-1]["text"]
    assert at.session_state["api_calls"] == 2
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    assert chat["title"] == "Present perfect là gì?"


def test_correction_flow_renders_card(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["mode"] = "correct"
    at.run()
    at.chat_input[0].set_value("My favourite hobby is play football.").run()
    assert not at.exception
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    assert chat["messages"][-1]["kind"] == "correction"
    assert any("Lỗi (1)" in m.value for m in at.markdown)
    # Practice button sends a chat message asking for exercises.
    at.button(key=f"practice_{at.session_state['active_chat_id']}_1").click().run()
    assert "5 câu bài tập" in fake_llm["stream"][-1][-1]["content"][-1]["text"]


def test_selected_model_is_used(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    used = []

    def recording_stream(system, messages, max_tokens, model=None):
        used.append(model)
        yield "ok"

    monkeypatch.setattr(llm_client, "stream", recording_stream)
    at = run_app()
    model_box = at.sidebar.selectbox(key="model")
    assert model_box.value == "gemini-3.5-flash-lite"  # Gemini default model is preselected
    at.chat_input[0].set_value("Câu 1").run()
    model_box = at.sidebar.selectbox(key="model")
    model_box.set_value("gemini-4-hydrogen").run()
    at.chat_input[0].set_value("Câu 2").run()
    assert used == ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]


def test_open_tab_follows_new_default_model(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    at = run_app()
    assert at.session_state["model"] == "gemini-3.5-flash-lite"
    use_env(GEMINI_API_KEY="AQ.test-abcd", MODEL="gemini-4-hydrogen")  # Secrets edited
    at.run()
    assert at.session_state["model"] == "gemini-4-hydrogen"
    assert at.sidebar.selectbox(key="model").value == "gemini-4-hydrogen"


def test_correction_text_too_long_is_blocked(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd", MAX_INPUT_CHARS="20")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["mode"] = "correct"
    at.run()
    at.chat_input[0].set_value("This text is definitely longer than twenty characters.").run()
    assert fake_llm["complete"] == []
    assert any("vượt giới hạn" in e.value for e in at.error)


def test_call_limit_blocks_third_message(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd", MAX_CALLS_PER_SESSION="2")
    at = run_app()
    at.chat_input[0].set_value("Câu 1").run()
    at.chat_input[0].set_value("Câu 2").run()
    assert at.chat_input[0].disabled
    assert any("hết lượt" in w.value for w in at.warning)
    with pytest.raises(AppTestError):  # input is locked, like in the browser
        at.chat_input[0].set_value("Câu 3").run()
    # Server-side guard also blocks queued sends (e.g. the practice button).
    at.session_state["pending_send"] = {"mode": "chat", "text": "Câu 3"}
    at.run()
    assert len(fake_llm["stream"]) == 2


def test_new_chat_and_switch_back(use_env, fake_llm):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    at = run_app()
    at.chat_input[0].set_value("Chat thứ nhất").run()
    first_id = at.session_state["active_chat_id"]
    at.sidebar.button[0].click().run()  # "+ Cuộc trò chuyện mới"
    second_id = at.session_state["active_chat_id"]
    assert second_id != first_id
    at.chat_input[0].set_value("Chat thứ hai").run()
    at.button(key=f"chat_{first_id}").click().run()
    chats = at.session_state["chats"]
    assert at.session_state["active_chat_id"] == first_id
    assert chats[first_id]["messages"][0]["text"] == "Chat thứ nhất"
    assert chats[second_id]["messages"][0]["text"] == "Chat thứ hai"


def test_image_not_resent_in_later_turns(use_env, fake_llm):
    from attachments import Attachment

    use_env(GEMINI_API_KEY="AQ.test-abcd")
    image = Attachment(name="photo.jpg", kind="image", size_bytes=10, media_type="image/jpeg", data_b64="QUJD")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["chats"] = {
        "c1": {
            "title": "Ảnh",
            "messages": [
                {"role": "user", "mode": "chat", "text": "Đọc giúp ảnh này", "attachments": [image]},
                {"role": "assistant", "kind": "text", "text": "Ảnh có 3 câu."},
            ],
        }
    }
    at.session_state["active_chat_id"] = "c1"
    at.session_state["api_calls"] = 1
    at.run()
    at.chat_input[0].set_value("Câu thứ hai sai ở đâu?").run()
    payload = fake_llm["stream"][-1]
    block_types = [b["type"] for m in payload for b in m["content"]]
    assert "image" not in block_types
    assert "[Đã đính kèm ảnh: photo.jpg]" in payload[0]["content"][0]["text"]


def test_mock_mode_works_without_key(use_env):
    use_env(MOCK_LLM="true")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["mode"] = "correct"
    at.run()
    assert not at.exception
    assert any("MOCK_LLM" in i.value for i in at.info)
    at.chat_input[0].set_value("Last week we was happy. He don't like it.").run()
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    result = chat["messages"][-1]["result"]
    assert [e["original"] for e in result["errors"]] == ["we was", "He don't"]
    assert result["corrected_text"] == "Last week we were happy. He doesn't like it."
    at.session_state["mode"] = "chat"
    at.chat_input[0].set_value("Present perfect là gì?").run()
    assert "Present perfect là gì?" in chat_text(at)


def chat_text(at) -> str:
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    return chat["messages"][-1]["text"]


def test_llm_error_is_shown_without_traceback(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")

    def failing_stream(*args, **kwargs):
        raise llm_client.LLMError("API key không hợp lệ. Kiểm tra biến `ANTHROPIC_API_KEY`.")
        yield  # pragma: no cover

    monkeypatch.setattr(llm_client, "stream", failing_stream)
    at = run_app()
    at.chat_input[0].set_value("Xin chào").run()
    assert not at.exception
    assert any("API key không hợp lệ" in e.value for e in at.error)


def test_quota_error_stays_under_message_and_retry_works(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    calls = []

    def flaky_stream(system, messages, max_tokens, model=None):
        calls.append(model)
        if model == "gemini-4-carbon":
            raise llm_client.LLMError(llm_client.quota_message(model))
        yield "Trả lời từ " + model

    monkeypatch.setattr(llm_client, "stream", flaky_stream)
    at = run_app()
    at.sidebar.selectbox(key="model").set_value("gemini-4-carbon").run()
    at.chat_input[0].set_value("Present perfect là gì?").run()

    assert not at.exception
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
    assert chat["messages"][0]["text"] == "Present perfect là gì?"  # the question is kept
    assert chat["messages"][1]["kind"] == "error"
    assert any("hết lưu lượng" in e.value for e in at.error)
    assert at.session_state["api_calls"] == 0  # failed call is not counted

    # Switch model, then retry: the same question is answered, the error bubble is gone.
    at.sidebar.selectbox(key="model").set_value("gemini-3.5-flash-lite").run()
    retry = [b for b in at.button if b.key and b.key.startswith("retry_")]
    assert len(retry) == 1
    retry[0].click().run()
    assert [m.get("kind") for m in chat["messages"]] == [None, "text"]
    assert chat["messages"][1]["text"] == "Trả lời từ gemini-3.5-flash-lite"
    assert calls == ["gemini-4-carbon", "gemini-3.5-flash-lite"]
    assert at.session_state["api_calls"] == 1


def test_lesson_mode_uses_lesson_prompt(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    systems = []

    def recording_stream(system, messages, max_tokens, model=None):
        systems.append(system)
        yield "**🔥 Khởi động**\nWhat did you do last weekend?"

    monkeypatch.setattr(llm_client, "stream", recording_stream)
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["mode"] = "lesson"
    at.run()
    at.chat_input[0].set_value("Thì quá khứ đơn").run()
    assert not at.exception
    assert "LESSON SCRIPT" in systems[0]
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    assert chat["messages"][0]["mode"] == "lesson"
    assert chat["messages"][1]["text"].startswith("**🔥 Khởi động**")


def test_rules_command_in_chat_is_not_sent_to_tutor(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    payloads = []

    def fake_complete(system, messages, max_tokens, model=None, json_mode=False):
        return json.dumps({"refused": False, "rules": ["Always praise effort first."], "summary_vi": "Khen trước."})

    def recording_stream(system, messages, max_tokens, model=None):
        payloads.append((system, messages))
        yield "ok"

    monkeypatch.setattr(llm_client, "complete", fake_complete)
    monkeypatch.setattr(llm_client, "stream", recording_stream)
    at = run_app()
    at.chat_input[0].set_value("/rules Luôn khen sự cố gắng trước").run()
    assert not at.exception
    chat = at.session_state["chats"][at.session_state["active_chat_id"]]
    assert chat["messages"][0]["command"] is True
    assert chat["messages"][1]["kind"] == "command"
    assert any("Always praise effort first." in w.value for w in at.warning)  # no GitHub -> warning level
    assert at.session_state["api_calls"] == 1

    at.chat_input[0].set_value("Hello").run()
    system, messages = payloads[-1]
    assert "Always praise effort first." in system  # rule reaches the tutor prompt
    texts = " ".join(b["text"] for m in messages for b in m["content"])
    assert "/rules" not in texts  # the command itself is never sent to the tutor


def test_update_prompt_command_apply_button(use_env, monkeypatch):
    use_env(GEMINI_API_KEY="AQ.test-abcd")
    old = llm_client.load_prompt("chat_system")

    def fake_complete(system, messages, max_tokens, model=None, json_mode=False):
        return json.dumps({"refused": False, "target": "chat_system", "new_prompt": old + "\n- Use emojis.",
                           "rules": [], "summary_vi": "Thêm emoji."})

    monkeypatch.setattr(llm_client, "complete", fake_complete)
    at = run_app()
    at.chat_input[0].set_value("/update-prompt Dùng emoji").run()
    assert llm_client.load_prompt("chat_system") == old
    apply = [b for b in at.button if b.key and b.key.startswith("apply_")]
    assert len(apply) == 1
    apply[0].click().run()
    assert not at.exception
    assert llm_client.load_prompt("chat_system").endswith("- Use emojis.")
    assert not [b for b in at.button if b.key and b.key.startswith("apply_")]


def test_changed_module_is_reloaded_on_next_run(use_env, fake_llm, monkeypatch):
    """Streamlit Cloud keeps imported modules after a git pull; app.py must reload them itself."""
    import importlib
    import os

    import mock_llm

    use_env(GEMINI_API_KEY="AQ.test-abcd")
    reloaded = []
    def fake_reload(module):  # record instead of re-importing (keeps class identity for other tests)
        reloaded.append(module.__name__)
        module.SOURCE_MTIME = os.path.getmtime(module.__file__)  # what a real reload would set
        return module

    monkeypatch.setattr(importlib, "reload", fake_reload)
    at = run_app()  # records current file times; nothing changed yet
    assert reloaded == []
    path = mock_llm.__file__
    stat = os.stat(path)
    old_mtime = mock_llm.SOURCE_MTIME
    try:
        os.utime(path, (stat.st_atime, stat.st_mtime + 10))  # simulate a pulled commit
        at.run()
        assert not at.exception
        # every loaded project module is reloaded, dependencies first
        assert reloaded[:3] == ["config", "attachments", "llm_client"]
        assert "mock_llm" in reloaded and reloaded.index("prompt_admin") > reloaded.index("correction")
        reloaded.clear()
        at.run()
        assert reloaded == []  # only once per change
    finally:
        os.utime(path, (stat.st_atime, stat.st_mtime))
        for name in ("config", "attachments", "llm_client", "mock_llm", "correction", "prompt_admin"):
            module = __import__(name)
            module.SOURCE_MTIME = os.path.getmtime(module.__file__)
        assert mock_llm.SOURCE_MTIME == old_mtime
