import sys
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[1]
if str(WEB_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_DIR))


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: calls the real LLM API (needs GEMINI_API_KEY or ANTHROPIC_API_KEY)")
