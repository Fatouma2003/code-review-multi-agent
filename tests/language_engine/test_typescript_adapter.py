"""Tests de l'adaptateur TypeScript."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.typescript_adapter import TypeScriptAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.registry import build_default_registry

SAMPLE = """\
import type { User } from './models/user';
import { Repo } from "../repo";

export abstract class Base {
  abstract run(): void;
}

export class UserService extends Base {
  private repo: Repo;

  constructor(repo: Repo) {
    super();
    this.repo = repo;
  }

  run(): void {}

  async find(id: number): Promise<User> {
    return this.repo.get(id);
  }
}

interface Shape {
  area(): number;
}

export function build<T>(x: T): T {
  return x;
}

export const make = (n: number): string => String(n);
"""


@pytest.fixture(scope="module")
def adapter() -> TypeScriptAdapter:
    return TypeScriptAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.ts")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Base", SymbolKind.CLASS, 4, 6, None),
        ("UserService", SymbolKind.CLASS, 8, 21, None),
        ("constructor", SymbolKind.METHOD, 11, 14, "UserService"),
        ("run", SymbolKind.METHOD, 16, 16, "UserService"),
        ("find", SymbolKind.METHOD, 18, 20, "UserService"),
        ("build", SymbolKind.FUNCTION, 27, 29, None),
        ("make", SymbolKind.FUNCTION, 31, 31, None),
    ]
    assert structure.language == "typescript"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.ts")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("./models/user", ["User"], True, 1),
        ("../repo", ["Repo"], True, 2),
    ]


def test_tsx_file_uses_tsx_grammar(adapter):
    structure = adapter.extract_structure("const App = () => <div>hi</div>;\n", "App.tsx")
    assert structure.has_syntax_errors is False
    assert [s.name for s in structure.symbols] == ["App"]


def test_syntax_error_gives_partial_result(adapter):
    structure = adapter.extract_structure("class {{{\n", "bad.ts")
    assert structure.has_syntax_errors is True


def test_availability():
    assert TypeScriptAdapter().is_available() is True
    assert TypeScriptAdapter(TreeSitterParser({})).is_available() is False


def test_default_registry_contains_javascript_and_typescript():
    registry = build_default_registry()
    assert {"javascript", "python", "typescript"} <= set(registry.registered_languages)
    selection = registry.resolve(["python", "javascript", "typescript"])
    assert sorted(selection.available) == ["javascript", "python", "typescript"]