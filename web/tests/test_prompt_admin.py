"""Web chat commands /update-prompt and /rules. LLM and GitHub are mocked."""

import json
import urllib.error

import pytest

import llm_client
import prompt_admin
from config import DEFAULTS, load_settings


@pytest.fixture
def settings_env(monkeypatch, tmp_path):
    def apply(**env):
        for name in ["ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GITHUB_TOKEN", *DEFAULTS]:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("GEMINI_API_KEY", "AQ.test-abcd")
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        settings = load_settings(tmp_path / "none.env")
        monkeypatch.setattr(prompt_admin, "get_settings", lambda: settings)
        monkeypatch.setattr(llm_client, "get_settings", lambda: settings)
        return settings

    return apply


@pytest.fixture
def editor_reply(monkeypatch):
    """Make the prompt-editor LLM call return the given dict."""
    calls = []

    def set_reply(reply: dict):
        def fake_complete(system, messages, max_tokens, model=None, json_mode=False):
            calls.append({"system": system, "user": messages[0]["content"], "json_mode": json_mode})
            return json.dumps(reply)

        monkeypatch.setattr(llm_client, "complete", fake_complete)
        return calls

    return set_reply


def run(text, mode="chat"):
    return prompt_admin.run(prompt_admin.parse_command(text), mode, None)


def test_parse_command():
    assert prompt_admin.parse_command("hello") is None
    cmd = prompt_admin.parse_command("/update-promt  Cho 8 câu")  # typo alias
    assert (cmd.name, cmd.arg) == ("update-prompt", "Cho 8 câu")
    assert prompt_admin.parse_command("/RULES list").name == "rules"
    assert prompt_admin.parse_command("/foo bar").name == "unknown"
    assert prompt_admin.needs_llm(prompt_admin.parse_command("/rules Luôn khen")) is True
    assert prompt_admin.needs_llm(prompt_admin.parse_command("/rules remove 1")) is False
    assert prompt_admin.needs_llm(prompt_admin.parse_command("/help")) is False


def test_help_and_unknown(settings_env):
    settings_env()
    assert "/update-prompt" in run("/help")["text"]
    reply = run("/foo")
    assert reply["level"] == "error" and "/foo" in reply["text"]


def test_rules_add_list_remove_in_memory(settings_env, editor_reply):
    settings_env()
    assert "Chưa có luật" in run("/rules")["text"]
    calls = editor_reply({"refused": False, "rules": ["Always praise one strength before pointing out mistakes."],
                          "summary_vi": "Bot sẽ khen trước.", "target": None, "new_prompt": None, "reason_vi": ""})
    reply = run("/rules Luôn khen một điểm tốt trước khi chỉ lỗi")
    assert reply["level"] == "warning"  # applied, but GitHub not configured
    assert "GITHUB_TOKEN" in reply["text"]
    assert calls[0]["json_mode"] is True and "<task>add_rule</task>" in calls[0]["user"]
    assert llm_client.load_rules() == ["Always praise one strength before pointing out mistakes."]
    assert "ADDITIONAL RULES FROM TEACHERS" in llm_client.load_system_prompt("chat_system")
    assert "# Teacher rules" in llm_client.load_prompt("rules")  # heading and comment kept

    assert "1. Always praise" in run("/rules list")["text"]
    assert run("/rules remove 5")["level"] == "error"
    assert "Đã xóa luật 1" in run("/rules xóa 1")["text"]
    assert llm_client.load_rules() == []


def test_rules_refused(settings_env, editor_reply):
    settings_env()
    editor_reply({"refused": True, "reason_vi": "Luật này bắt bot làm bài hộ.", "rules": []})
    reply = run("/rules Viết hộ học sinh bài luận khi được nhờ")
    assert reply["level"] == "warning" and "làm bài hộ" in reply["text"]
    assert llm_client.load_rules() == []


def test_rules_mock_mode_saves_raw_text(settings_env):
    settings_env(MOCK_LLM="true")
    run("/rules Luôn khen trước")
    assert llm_client.load_rules() == ["Luôn khen trước"]


def test_update_prompt_propose_and_apply(settings_env, editor_reply):
    settings_env()
    old = llm_client.load_prompt("lesson_system")
    new = old.replace("about 5 questions", "about 8 questions").replace("Câu 1/5", "Câu 1/8")
    editor_reply({"refused": False, "target": "lesson_system", "new_prompt": new, "rules": [],
                  "summary_vi": "Bài luyện có 8 câu.", "reason_vi": ""})
    proposal = run("/update-prompt Ở chế độ Luyện tập cho 8 câu", mode="lesson")
    assert proposal["kind"] == "prompt_proposal" and proposal["status"] == "pending"
    assert "about 8 questions" in prompt_admin.proposal_diff(proposal)
    assert llm_client.load_prompt("lesson_system") == old  # nothing changes before "Áp dụng"

    prompt_admin.apply_proposal(proposal)
    assert proposal["status"] == "applied"
    assert "about 8 questions" in llm_client.load_prompt("lesson_system")
    assert "about 8 questions" in llm_client.load_system_prompt("lesson_system")


def test_update_prompt_stale_proposal(settings_env, editor_reply):
    settings_env()
    old = llm_client.load_prompt("chat_system")
    editor_reply({"refused": False, "target": "chat_system", "new_prompt": old + "\n- Be brief.", "rules": [], "summary_vi": ""})
    first = run("/update-prompt Ngắn gọn hơn")
    second = run("/update-prompt Ngắn gọn hơn")
    prompt_admin.apply_proposal(first)
    prompt_admin.apply_proposal(second)
    assert first["status"] == "applied"
    assert second["status"] == "stale"


@pytest.mark.parametrize(
    "target, mutate, expected",
    [
        ("correction_system", lambda t: t.replace('"errors"', '"mistakes"'), "JSON"),
        ("chat_system", lambda t: t.replace("minors", "everyone"), "vị thành niên"),
        ("chat_system", lambda t: t, "không khác"),
        ("chat_system", lambda t: "", "rỗng"),
    ],
)
def test_update_prompt_guards(settings_env, editor_reply, target, mutate, expected):
    settings_env()
    editor_reply({"refused": False, "target": target, "new_prompt": mutate(llm_client.load_prompt(target)),
                  "rules": [], "summary_vi": ""})
    reply = run("/update-prompt something")
    assert reply["kind"] == "command" and reply["level"] == "error"
    assert expected in reply["text"]


def test_update_prompt_needs_real_ai_in_mock_mode(settings_env):
    settings_env(MOCK_LLM="true")
    assert run("/update-prompt abc")["level"] == "error"


def test_github_save_called_when_configured(settings_env, editor_reply, monkeypatch):
    settings_env(GITHUB_TOKEN="ghp_test_token_1234", GITHUB_REPO="owner/repo", GITHUB_BRANCH="main")
    requests = []

    def fake_request(method, url, token, body=None):
        requests.append((method, url, body))
        if method == "GET":
            return {"sha": "oldsha"}
        return {"commit": {"sha": "abcdef1234567"}}

    monkeypatch.setattr(prompt_admin, "_github_request", fake_request)
    editor_reply({"refused": False, "rules": ["Be kind."], "summary_vi": ""})
    reply = run("/rules Hãy tử tế")
    assert reply["level"] == "success" and "abcdef1" in reply["text"]
    method, url, body = requests[1]
    assert method == "PUT" and url.endswith("/repos/owner/repo/contents/web/prompts/rules.md")
    assert body["sha"] == "oldsha" and body["branch"] == "main"


def test_github_failure_still_applies_in_memory(settings_env, editor_reply, monkeypatch):
    settings_env(GITHUB_TOKEN="ghp_bad", GITHUB_REPO="owner/repo")

    def failing_request(method, url, token, body=None):
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(prompt_admin, "_github_request", failing_request)
    editor_reply({"refused": False, "rules": ["Be kind."], "summary_vi": ""})
    reply = run("/rules Hãy tử tế")
    assert reply["level"] == "warning" and "GITHUB_TOKEN không hợp lệ" in reply["text"]
    assert llm_client.load_rules() == ["Be kind."]


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("In chat mode, always praise first.", "Always praise first."),
        ("In the lesson mode, ask one question at a time.", "Ask one question at a time."),
        ("When correcting writing, quote the student.", "Quote the student."),
        ("During practice sessions, be brief.", "Be brief."),
        ("Always praise first.", "Always praise first."),
        ("In English, use short sentences.", "In English, use short sentences."),  # not a mode
    ],
)
def test_strip_mode_prefix(rule, expected):
    assert prompt_admin.strip_mode_prefix(rule) == expected


def test_rule_without_mode_applies_everywhere(settings_env, editor_reply):
    settings_env()
    editor_reply({"refused": False, "rules": ["In chat mode, always greet the student with 'Xin chào!'."], "summary_vi": ""})
    run("/rules Luôn chào học sinh bằng câu 'Xin chào!'", mode="chat")
    assert llm_client.load_rules() == ["Always greet the student with 'Xin chào!'."]


def test_rule_naming_a_mode_keeps_prefix(settings_env, editor_reply):
    settings_env()
    editor_reply({"refused": False, "rules": ["In lesson mode, give 8 questions."], "summary_vi": ""})
    run("/rules Ở chế độ Luyện tập cho 8 câu")
    assert llm_client.load_rules() == ["In lesson mode, give 8 questions."]
