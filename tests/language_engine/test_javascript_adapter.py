"""Tests de l'adaptateur JavaScript."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.javascript_adapter import JavaScriptAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
import fs from 'fs';
import { readFile, writeFile as wf } from "./io/files";
import * as path from 'path';
import './polyfill';
export { helper } from '../lib/helper';
export * from './types';
const lodash = require('lodash');

class Service extends Base {
  constructor() {
    super();
  }

  run() {
    return 1;
  }
}

function topLevel(a, b) {
  return a + b;
}

const arrow = (x) => x * 2;

async function* gen() {
  yield 1;
}

const lazy = () => import('./lazy');
"""


@pytest.fixture(scope="module")
def adapter() -> JavaScriptAdapter:
    return JavaScriptAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.js")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Service", SymbolKind.CLASS, 9, 17, None),
        ("constructor", SymbolKind.METHOD, 10, 12, "Service"),
        ("run", SymbolKind.METHOD, 14, 16, "Service"),
        ("topLevel", SymbolKind.FUNCTION, 19, 21, None),
        ("arrow", SymbolKind.FUNCTION, 23, 23, None),
        ("gen", SymbolKind.FUNCTION, 25, 27, None),
        ("lazy", SymbolKind.FUNCTION, 29, 29, None),
    ]
    assert structure.language == "javascript"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.js")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("fs", ["default"], False, 1),
        ("./io/files", ["readFile", "writeFile"], True, 2),
        ("path", ["*"], False, 3),
        ("./polyfill", [], True, 4),
        ("../lib/helper", ["helper"], True, 5),
        ("./types", ["*"], True, 6),
        ("lodash", [], False, 7),
        ("./lazy", [], True, 29),
    ]


def test_require_keeps_raw_text_as_evidence(adapter):
    structure = adapter.extract_structure("const m = require('x');\n", "a.js")
    assert structure.imports[0].module == "x"
    assert structure.imports[0].raw == "require('x')"


def test_dynamic_require_is_ignored(adapter):
    structure = adapter.extract_structure("const x = require(name);\n", "a.js")
    assert structure.imports == []


def test_jsx_is_supported(adapter):
    structure = adapter.extract_structure("const App = () => <div>hi</div>;\n", "App.jsx")
    assert structure.has_syntax_errors is False
    assert [s.name for s in structure.symbols] == ["App"]


def test_syntax_error_gives_partial_result(adapter):
    structure = adapter.extract_structure("function (:\n", "bad.js")
    assert structure.has_syntax_errors is True


def test_empty_source(adapter):
    structure = adapter.extract_structure("", "empty.js")
    assert structure.symbols == []
    assert structure.imports == []


def test_availability():
    assert JavaScriptAdapter().is_available() is True
    assert JavaScriptAdapter(TreeSitterParser({})).is_available() is False