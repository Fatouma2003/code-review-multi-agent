"""Tests du détecteur de langages."""

import pytest
from src.language_engine.detector import LanguageDetector


@pytest.fixture(scope="module")
def detector() -> LanguageDetector:
    return LanguageDetector()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/app.py", "python"),
        ("web/index.js", "javascript"),
        ("web/App.tsx", "typescript"),
        ("src/Main.java", "java"),
        ("lib/util.cpp", "cpp"),
        ("cmd/main.go", "go"),
        ("src/lib.rs", "rust"),
        ("Main.JAVA", "java"),  # insensible à la casse
        ("README.md", None),
        ("Makefile", None),
    ],
)
def test_detect_language_by_extension(detector, path, expected):
    assert detector.detect_language(path) == expected


def test_windows_paths_are_normalized(detector):
    result = detector.detect([r"src\core\main.py"])
    assert result.files_by_language == {"python": ["src/core/main.py"]}


def test_multi_language_project(detector):
    result = detector.detect(
        [
            "backend/app.py",
            "backend/utils.py",
            "frontend/index.js",
            "service/Main.java",
            "service/pom.xml",
            "frontend/package.json",
            "tools/Parser.kt",
            "README.md",
            "node_modules/lib/index.js",
        ]
    )
    assert set(result.languages) == {"python", "javascript", "java"}
    assert result.languages[0] == "python"  # le plus présent en premier
    assert result.summary() == {"python": 2, "javascript": 1, "java": 1}
    assert result.unsupported_files == {"Kotlin": ["tools/Parser.kt"]}
    assert result.project_config_files["java"] == ["service/pom.xml"]
    assert result.project_config_files["javascript"] == ["frontend/package.json"]
    assert "README.md" in result.ignored_files
    assert "node_modules/lib/index.js" in result.ignored_files


def test_detect_directory(detector, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("//x", encoding="utf-8")

    result = detector.detect_directory(tmp_path)
    assert result.files_by_language == {"python": ["src/a.py"]}


def test_detect_directory_invalid_path(detector, tmp_path):
    with pytest.raises(NotADirectoryError):
        detector.detect_directory(tmp_path / "inexistant")


def test_missing_config_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        LanguageDetector(tmp_path / "nope.yaml")