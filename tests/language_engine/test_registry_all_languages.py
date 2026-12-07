"""Le registre par défaut expose tous les adaptateurs du cahier des charges."""

from src.language_engine.registry import build_default_registry

ALL_LANGUAGES = [
    "c",
    "cpp",
    "csharp",
    "go",
    "java",
    "javascript",
    "php",
    "python",
    "ruby",
    "rust",
    "typescript",
]


def test_default_registry_contains_all_languages():
    registry = build_default_registry()
    assert registry.registered_languages == ALL_LANGUAGES


def test_every_adapter_is_available():
    selection = build_default_registry().resolve(ALL_LANGUAGES)
    assert sorted(selection.available) == ALL_LANGUAGES
