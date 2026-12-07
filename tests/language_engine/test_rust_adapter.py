"""Tests de l'adaptateur Rust."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.rust_adapter import RustAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
use std::collections::{HashMap, HashSet};
use crate::utils::helper;
use super::*;

mod config;

pub struct Server {
    name: String,
}

pub trait Handler {
    fn handle(&self);
}

impl Server {
    pub fn new() -> Self {
        Server { name: String::new() }
    }

    fn run(&self) {}
}

fn main() {}
"""


@pytest.fixture(scope="module")
def adapter() -> RustAdapter:
    return RustAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "lib.rs")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Server", SymbolKind.CLASS, 7, 9, None),
        ("Handler", SymbolKind.CLASS, 11, 13, None),
        ("new", SymbolKind.METHOD, 16, 18, "Server"),  # fonctions d'un bloc `impl`
        ("run", SymbolKind.METHOD, 20, 20, "Server"),
        ("main", SymbolKind.FUNCTION, 23, 23, None),
    ]
    assert structure.language == "rust"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "lib.rs")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("std::collections", ["HashMap", "HashSet"], False, 1),
        ("crate::utils", ["helper"], True, 2),
        ("super", ["*"], True, 3),
        ("config", [], True, 5),  # `mod config;` : dépendance vers le sous-module
    ]


def test_inline_module_is_not_an_import(adapter):
    structure = adapter.extract_structure("mod inner { pub fn f() {} }\n", "a.rs")
    assert structure.imports == []
    assert [s.name for s in structure.symbols] == ["f"]


def test_availability():
    assert RustAdapter().is_available() is True
    assert RustAdapter(TreeSitterParser({})).is_available() is False
