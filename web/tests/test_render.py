import re

import pytest

from correction import practice_prompt, render_diff_html, render_highlight_html, result_to_markdown


def strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


def test_diff_no_change():
    out = render_diff_html("I like cats.", "I like cats.")
    assert "<del" not in out and "<ins" not in out
    assert out == "I like cats."


def test_diff_insert_only():
    out = render_diff_html("I like cat.", "I like the cat.")
    assert "<del" not in out
    assert re.search(r"<ins[^>]*>the ?</ins>|<ins[^>]*> ?the</ins>", out)


def test_diff_delete_only():
    out = render_diff_html("I very like cats.", "I like cats.")
    assert "<ins" not in out
    assert "very" in re.search(r"<del[^>]*>(.*?)</del>", out).group(1)


def test_diff_replace():
    out = render_diff_html("we was happy", "we were happy")
    assert ">was</del>" in out and ">were</ins>" in out


def test_diff_escapes_script():
    out = render_diff_html("<script>alert(1)</script> hi", "<script>alert(2)</script> hi")
    assert "<script>" not in out
    assert "&lt;script&gt;" in out


def test_diff_newlines_become_br():
    out = render_diff_html("Line one.\n\nLine two.", "Line one.\n\nLine two.")
    assert "\n" not in out and out.count("<br>") == 2


def test_highlight_repeated_phrase():
    text = "I go to school. Then I go to school again."
    errors = [
        {"original": "go to school", "type": "grammar", "hint_vi": "first"},
        {"original": "go to school", "type": "vocabulary", "hint_vi": "second"},
    ]
    out = render_highlight_html(text, errors)
    assert out.count("<mark") == 2
    assert 'title="first"' in out and 'title="second"' in out
    assert strip_tags(out) == text


def test_highlight_missing_phrase_is_skipped():
    out = render_highlight_html("Hello world.", [{"original": "absent", "type": "grammar", "hint_vi": "x"}])
    assert "<mark" not in out
    assert out == "Hello world."


def test_highlight_escapes_html():
    out = render_highlight_html("a <b> c", [{"original": "<b>", "type": "grammar", "hint_vi": '"quote"'}])
    assert "<b>" not in out
    assert "&lt;b&gt;" in out and "&quot;quote&quot;" in out


@pytest.mark.parametrize("hint_only", [False, True])
def test_markdown_export(hint_only):
    result = {
        "transcribed_text": None,
        "corrected_text": "We were happy.",
        "errors": [
            {"original": "we was", "correction": None if hint_only else "we were", "type": "grammar",
             "explanation_vi": "Chủ ngữ số nhiều.", "hint_vi": "Xem lại to be.", "example": "They were late."}
        ],
        "suggestions": [{"original": "happy", "improved": "delighted", "reason_vi": "Từ mạnh hơn."}],
        "overall_feedback_vi": "Khá tốt.",
        "estimated_level": "A2",
        "teacher": {"scores": {"grammar": 6, "vocabulary": 7, "coherence": 8, "task_achievement": 5},
                    "comment_for_student_vi": "Cố gắng lên."},
    }
    md = result_to_markdown(result, "We was happy.", hint_only=hint_only)
    assert "Khá tốt." in md and "Trình độ ước tính" in md and "Cố gắng lên." in md
    if hint_only:
        assert "we were" not in md and "delighted" not in md and "Xem lại to be." in md
    else:
        assert "we were" in md and "delighted" in md


def test_practice_prompt_lists_errors():
    prompt = practice_prompt({"errors": [{"original": "we was", "type": "grammar"}]})
    assert "5 câu" in prompt and "we was" in prompt and "chưa cho đáp án" in prompt
