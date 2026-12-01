"""Real API calls. Skipped automatically unless a usable key for PROVIDER is configured."""

import pytest

from config import get_settings

_settings = get_settings()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not _settings.api_key or bool(_settings.key_problem()) or _settings.mock_llm,
        reason="needs a valid key for the active PROVIDER and MOCK_LLM off",
    ),
]

S01 = (
    "My favourite hobby is play football. I play it with my friend every weekends. "
    "Football make me feel happy and healthy. Last week, my team win a match and we was very excited."
)


def test_request_correction_returns_valid_dict():
    from correction import request_correction

    result = request_correction(S01, [], "Write about your favourite hobby.", "teacher", "auto", False)
    assert result["errors"], "expected at least one error"
    for err in result["errors"]:
        assert err["original"] in S01
    assert result["teacher"] is not None
    assert result["overall_feedback_vi"]
