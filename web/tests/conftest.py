import sys
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[1]
if str(WEB_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_DIR))


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: calls the real LLM API (needs GEMINI_API_KEY or ANTHROPIC_API_KEY)")


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_prompt_overrides():
    """Runtime prompt overrides are process-wide; keep tests independent."""
    import llm_client

    llm_client.clear_prompt_overrides()
    yield
    llm_client.clear_prompt_overrides()
