"""Canned answers for MOCK_LLM=true: lets people try the UI without an API key. No API calls."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

MOCK_NOTICE_VI = "🧪 Chế độ thử giao diện (MOCK_LLM): câu trả lời là mẫu cố định, không phải AI thật."

SAMPLE_TRANSCRIPTION = (
    "My best friend name is Nam. He don't like vegetables. Does he plays games every day? "
    "Yes, he play games with me after school."
)

# (pattern, replacement, type, explanation_vi, hint_vi, example)
RULES = [
    (r"\bwe was\b", "we were", "grammar", "'We' đi với 'were' ở thì quá khứ.", "'We' đi với was hay were?", "We were tired after the trip."),
    (r"\bthey was\b", "they were", "grammar", "'They' đi với 'were' ở thì quá khứ.", "'They' đi với was hay were?", "They were at home."),
    (r"\b(he|she) don't\b", r"\1 doesn't", "grammar", "Chủ ngữ ngôi thứ ba số ít dùng 'doesn't'.", "Chủ ngữ số ít dùng don't hay doesn't?", "She doesn't like milk."),
    (r"\bdoes (he|she) plays\b", r"does \1 play", "grammar", "Sau 'does' động từ giữ nguyên mẫu.", "Sau 'does' động từ có thêm -s không?", "Does he play the guitar?"),
    (r"\bevery weekends\b", "every weekend", "grammar", "Sau 'every' luôn dùng danh từ số ít.", "Sau 'every' danh từ số ít hay số nhiều?", "I go swimming every Sunday."),
    (r"\bis play\b", "is playing", "grammar", "Nói về sở thích sau 'is' dùng danh động từ (V-ing).", "Động từ sau 'is' cần ở dạng nào?", "My hobby is reading comics."),
    (r"\bI very like\b", "I really like", "word_order", "Không dùng 'very' trước động từ; dùng 'really like' hoặc 'like ... very much'.", "'very' có đứng trước động từ được không?", "I really like this song."),
    (r"\bopen the light\b", "turn on the light", "vocabulary", "Bật đèn là 'turn on the light', không dịch từng chữ 'mở'.", "Tiếng Anh dùng động từ nào để bật đèn?", "Please turn on the light."),
    (r"\bclose the light\b", "turn off the light", "vocabulary", "Tắt đèn là 'turn off the light'.", "Tiếng Anh dùng động từ nào để tắt đèn?", "Turn off the light before you sleep."),
    (r"\bFootball make\b", "Football makes", "grammar", "Chủ ngữ số ít ở hiện tại đơn, động từ thêm -s.", "Chủ ngữ số ít thì động từ thế nào?", "Music makes me relaxed."),
    (r"\bmy team win\b", "my team won", "grammar", "'Last week' là quá khứ, dùng 'won'.", "Có 'last week' thì chia thì gì?", "We won the game yesterday."),
    (r"\bhave (\w+) room\b", r"have \1 rooms", "grammar", "Sau số đếm lớn hơn 1, danh từ ở số nhiều.", "Danh từ sau số đếm cần ở dạng nào?", "There are three rooms."),
]


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def correction(text: str, role: str, from_image: bool) -> dict:
    """Build a plausible correction result from simple pattern rules."""
    _sleep(1.0)
    source = SAMPLE_TRANSCRIPTION if from_image else text
    corrected = source
    errors = []
    for pattern, replacement, err_type, explanation, hint, example in RULES:
        for match in re.finditer(pattern, source, flags=re.IGNORECASE):
            original = match.group(0)
            fixed = match.expand(replacement)
            if original[0].isupper():
                fixed = fixed[0].upper() + fixed[1:]
            errors.append(
                {
                    "original": original,
                    "correction": fixed,
                    "type": err_type,
                    "explanation_vi": explanation,
                    "hint_vi": hint,
                    "example": example,
                    "_pos": match.start(),
                }
            )
            corrected = corrected.replace(original, fixed, 1)
    errors.sort(key=lambda e: e.pop("_pos"))

    count = len(errors)
    result = {
        "transcribed_text": SAMPLE_TRANSCRIPTION if from_image else None,
        "corrected_text": corrected,
        "errors": errors,
        "suggestions": [
            {
                "original": "very",
                "improved": "really",
                "reason_vi": "Thay 'very' bằng từ khác để câu văn đa dạng hơn. (gợi ý mẫu)",
            }
        ],
        "overall_feedback_vi": (
            f"(Kết quả mẫu) Bài viết có {count} lỗi được phát hiện bằng luật đơn giản. "
            "Khi có API key, gia sư AI sẽ nhận xét chi tiết theo đúng bài của bạn."
            if count
            else "(Kết quả mẫu) Không tìm thấy lỗi trong danh sách luật mẫu. Khi có API key, AI sẽ chấm thật."
        ),
        "estimated_level": "A2",
        "teacher": None,
    }
    if role == "teacher":
        result["teacher"] = {
            "scores": {"grammar": max(10 - count, 3), "vocabulary": 7, "coherence": 7, "task_achievement": 7},
            "comment_for_student_vi": (
                "(Nhận xét mẫu) Em đã viết rõ ý và đúng chủ đề. Hãy chú ý chia động từ theo chủ ngữ "
                "và thì của câu. Cô/thầy tin em sẽ tiến bộ nhanh nếu luyện thêm."
            ),
        }
    return result


def chat_reply(question: str) -> Iterator[str]:
    """Stream a canned tutor answer word by word."""
    answer = (
        f"_(Câu trả lời mẫu — chế độ thử giao diện)_\n\n"
        f"Bạn vừa hỏi: “{question.strip()[:120]}”.\n\n"
        "**Thì hiện tại hoàn thành** (present perfect) dùng cho hành động đã xảy ra và còn liên quan tới hiện tại.\n\n"
        "- **Cấu trúc:** S + have/has + V3\n"
        "- **Ví dụ:** *I have lived here for 5 years.* / *She has just finished her homework.*\n"
        "- **Lỗi hay gặp:** dùng với mốc quá khứ cụ thể — ❌ *I have visited Hue last year.*\n\n"
        "Khi có API key, gia sư AI sẽ trả lời đúng câu hỏi của bạn."
    )
    for token in re.findall(r"\S+\s*", answer):
        _sleep(0.02)
        yield token
