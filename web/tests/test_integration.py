"""Real API calls. Skipped automatically when ANTHROPIC_API_KEY is not configured."""

import pytest

from config import get_settings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not get_settings().anthropic_api_key.startswith("sk-ant-api") or get_settings().mock_llm,
        reason="needs a Console API key (sk-ant-api...) and MOCK_LLM off",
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
