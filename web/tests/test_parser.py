import json

import pytest

from correction import build_user_message, parse_json, validate

SAMPLE = {
    "transcribed_text": None,
    "corrected_text": "I like playing football.",
    "errors": [
        {
            "original": "like play",
            "correction": "like playing",
            "type": "grammar",
            "explanation_vi": "Sau like dùng V-ing.",
            "hint_vi": "Xem lại dạng động từ sau like.",
            "example": "I like reading.",
        }
    ],
    "suggestions": [],
    "overall_feedback_vi": "Tốt.",
    "estimated_level": "A2",
    "teacher": None,
}


def test_parse_clean_json():
    assert parse_json(json.dumps(SAMPLE)) == SAMPLE


def test_parse_code_fence():
    assert parse_json("```json\n" + json.dumps(SAMPLE) + "\n```") == SAMPLE
    assert parse_json("```\n" + json.dumps(SAMPLE) + "\n```") == SAMPLE


def test_parse_extra_text_around():
    raw = "Here is the result:\n" + json.dumps(SAMPLE) + "\nHope this helps!"
    assert parse_json(raw) == SAMPLE


@pytest.mark.parametrize("raw", ["", "no json here", '{"a": 1,,}', "[1, 2]", '{"unterminated": "x"'])
def test_parse_broken_json(raw):
    with pytest.raises(ValueError):
        parse_json(raw)


def test_build_user_message_text():
    msg = build_user_message("I like play.", "Hobby", "student", "A2", False)
    assert "role: student" in msg and "level: A2" in msg and "hint_only: false" in msg
    assert "<task>Hobby</task>" in msg
    assert "I like play." in msg
    assert "source: attached_image" not in msg


def test_build_user_message_image():
    msg = build_user_message("ignored", "", "teacher", "auto", True, from_image=True)
    assert "source: attached_image" in msg
    assert "hint_only: true" in msg
    assert "ignored" not in msg


def test_validate_drops_unknown_original_and_fixes_type():
    result = {
        **SAMPLE,
        "errors": [
            SAMPLE["errors"][0],
            {**SAMPLE["errors"][0], "original": "not in text"},
            {**SAMPLE["errors"][0], "original": "football", "type": "weird"},
            "garbage",
        ],
    }
    out = validate(result, "I like play football.")
    assert [e["original"] for e in out["errors"]] == ["like play", "football"]
    assert out["errors"][1]["type"] == "grammar"


def test_validate_uses_transcribed_text():
    result = {**SAMPLE, "transcribed_text": "I like play games."}
    out = validate(result, "")
    assert out["transcribed_text"] == "I like play games."
    assert len(out["errors"]) == 1


def test_validate_fills_missing_keys():
    out = validate({}, "Some text.")
    assert out["errors"] == [] and out["suggestions"] == []
    assert out["corrected_text"] == "Some text."
    assert out["teacher"] is None
    assert out["estimated_level"] == ""


def test_validate_hint_only_hides_answers():
    out = validate(SAMPLE, "I like play football.", hint_only=True)
    assert out["errors"][0]["correction"] is None
    assert out["corrected_text"] == "I like play football."


def test_validate_teacher_scores_clamped():
    result = {**SAMPLE, "teacher": {"scores": {"grammar": 12, "vocabulary": "7", "coherence": None}, "comment_for_student_vi": "Tốt"}}
    out = validate(result, "I like play football.")
    assert out["teacher"]["scores"] == {"grammar": 10, "vocabulary": 7, "coherence": 0, "task_achievement": 0}
