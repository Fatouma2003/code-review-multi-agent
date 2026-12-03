from config.settings import Settings


def test_settings_defaults():
    assert Settings().llm_provider in {"anthropic", "openai", "gemini", "local"}
