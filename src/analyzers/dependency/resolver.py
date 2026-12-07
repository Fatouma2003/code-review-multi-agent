"""Résolution des imports : relie un import à un ou plusieurs fichiers *du projet*.

Un import qui ne correspond à aucun fichier du projet est considéré comme externe
(bibliothèque standard ou dépendance tierce) : aucune arête n'est créée, rien n'est inventé.
La résolution est heuristique (Tree-sitter n'est pas un analyseur sémantique) ; les limites
connues sont documentées dans README.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterable, Sequence

from src.core.models import ImportStatement

_JS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
_C_EXTENSIONS = (".h", ".hpp", ".hh", ".hxx", ".c", ".cc", ".cpp", ".cxx")
_PY_ROOTS = ("", "src/", "lib/", "app/")
_RUBY_ROOTS = ("", "lib/", "app/")
_RUST_ROOTS = ("", "src/")


def normalize_path(path: str) -> str:
    """Chemin POSIX normalisé, relatif à la racine du projet."""
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def join_relative(importer: str, spec: str) -> str | None:
    """Chemin résolu depuis le dossier du fichier importeur (None si on sort du projet)."""
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))
    return None if joined.startswith("..") else joined


class FileIndex:
    """Index des fichiers du projet pour retrouver la cible d'un import."""

    def __init__(self, paths: Iterable[str]) -> None:
        self.paths = sorted({normalize_path(path) for path in paths})
        self._set = frozenset(self.paths)

    def exact(self, candidate: str) -> str | None:
        return candidate if candidate in self._set else None

    def first_exact(self, candidates: Iterable[str]) -> str | None:
        return next((c for c in candidates if c in self._set), None)

    def rooted(self, candidate: str, roots: Sequence[str]) -> str | None:
        """Candidat cherché sous chacune des racines de sources connues."""
        return self.first_exact(root + candidate for root in roots)

    def suffix(self, candidate: str) -> str | None:
        """Fichier dont le chemin se termine par `candidate` (le plus proche de la racine)."""
        matches = [p for p in self.paths if p == candidate or p.endswith("/" + candidate)]
        return min(matches, key=lambda p: (p.count("/"), p)) if matches else None

    def in_directory(self, directory: str, extensions: Sequence[str]) -> list[str]:
        """Fichiers situés directement dans un dossier se terminant par `directory`."""
        found = []
        for path in self.paths:
            folder, _, name = path.rpartition("/")
            if name.endswith(tuple(extensions)) and (
                folder == directory or folder.endswith("/" + directory)
            ):
                found.append(path)
        return found


Resolver = Callable[[ImportStatement, str, FileIndex], list[str]]


def _unique(items: Iterable[str | None], importer: str) -> list[str]:
    """Cibles uniques, dans l'ordre, sans auto-référence."""
    seen: list[str] = []
    for item in items:
        if item and item != importer and item not in seen:
            seen.append(item)
    return seen


# --------------------------------------------------------------------------- Python


def _py_candidates(prefix: str) -> list[str]:
    return [f"{prefix}.py", f"{prefix}/__init__.py"] if prefix else ["__init__.py"]


def resolve_python(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    dots = len(imp.module) - len(imp.module.lstrip("."))
    parts = [part for part in imp.module.lstrip(".").split(".") if part]
    names = [name for name in imp.names if name != "*"]
    targets: list[str | None] = []

    if dots:  # import relatif : on remonte de (dots - 1) dossiers
        base = posixpath.dirname(importer)
        for _ in range(dots - 1):
            base = posixpath.dirname(base)
        prefix = posixpath.join(base, *parts) if parts else base
        if parts:
            targets.append(index.first_exact(_py_candidates(prefix)))
        else:
            targets.append(index.exact(posixpath.join(base, "__init__.py")))
        for name in names:
            targets.append(index.first_exact(_py_candidates(posixpath.join(prefix, name))))
    else:
        prefix = "/".join(parts)
        for candidate in _py_candidates(prefix):
            targets.append(index.rooted(candidate, _PY_ROOTS))
            if targets[-1]:
                break
        for name in names:
            for candidate in _py_candidates(f"{prefix}/{name}"):
                found = index.rooted(candidate, _PY_ROOTS)
                if found:
                    targets.append(found)
                    break
    return _unique(targets, importer)


# --------------------------------------------------------------- JavaScript/TypeScript


def resolve_javascript(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    if not imp.module.startswith("."):
        return []  # paquet npm (ou alias tsconfig non géré) : externe
    base = join_relative(importer, imp.module)
    if base is None:
        return []
    stem = re.sub(r"\.(?:c|m)?jsx?$", "", base)  # './x.js' peut désigner x.ts en TypeScript
    candidates = [base, *(base + ext for ext in _JS_EXTENSIONS)]
    candidates += [f"{base}/index{ext}" for ext in _JS_EXTENSIONS]
    candidates += [stem + ".ts", stem + ".tsx"] if stem != base else []
    return _unique([index.first_exact(candidates)], importer)


# ------------------------------------------------------------------------------ Java


def resolve_java(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    path = imp.module.replace(".", "/")
    names = [name for name in imp.names if name != "*"]
    if "*" in imp.names:
        class_file = index.suffix(path + ".java")  # import static a.B.*
        return _unique(
            [class_file] if class_file else index.in_directory(path, (".java",)), importer
        )
    targets = [index.suffix(f"{path}/{name}.java") for name in names]
    if names and not any(targets):  # import static a.B.membre -> fichier de la classe B
        targets = [index.suffix(path + ".java")]
    if not names:
        targets = [index.suffix(path + ".java")]
    return _unique(targets, importer)


# ----------------------------------------------------------------------------- C / C++


def resolve_c(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    if imp.is_relative:  # #include "x.h" : dossier courant, sinon dossiers d'inclusion du projet
        local = join_relative(importer, imp.module)
        found = index.exact(local) if local else None
        return _unique([found or index.suffix(normalize_path(imp.module))], importer)
    if "/" in imp.module:  # #include <projet/x.h> : seulement si le fichier existe dans le projet
        return _unique([index.suffix(imp.module)], importer)
    return []


# ------------------------------------------------------------------------------- C#


def resolve_csharp(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    """Heuristique : un namespace correspond à un dossier (Company.App.Services -> Services)."""
    parts = imp.module.split(".")
    for start in range(min(2, len(parts))):  # namespace complet, puis sans la racine
        files = index.in_directory("/".join(parts[start:]), (".cs",))
        if files:
            return _unique(files, importer)
    return []


# -------------------------------------------------------------------------------- Go


def resolve_go(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    """Chemin d'import -> dossier du projet (on retire les préfixes de module un par un)."""
    parts = imp.module.split("/")
    if imp.module.startswith("."):
        base = join_relative(importer, imp.module)
        files = [f for f in index.in_directory(base, (".go",))] if base else []
    else:
        files = []
        minimum = 1 if len(parts) == 1 else 2
        for start in range(len(parts) - minimum + 1):
            files = index.in_directory("/".join(parts[start:]), (".go",))
            if files:
                break
    return _unique([f for f in files if not f.endswith("_test.go")], importer)


# ------------------------------------------------------------------------------ PHP


def resolve_php(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    if "\\" not in imp.module and ("/" in imp.module or imp.module.endswith(".php")):
        # require 'x.php' : relatif au fichier, sinon suffixe de chemin
        local = join_relative(importer, imp.module.lstrip("/")) if imp.is_relative else None
        found = index.exact(local) if local else None
        return _unique([found or index.suffix(imp.module.lstrip("./"))], importer)
    # use App\Models\User : PSR-4, on retire les préfixes de namespace un par un
    segments = [seg for seg in imp.module.split("\\") if seg]
    targets: list[str | None] = []
    for name in imp.names or [""]:
        full = [*segments, name] if name else segments
        for start in range(len(full)):
            found = index.suffix("/".join(full[start:]) + ".php")
            if found:
                targets.append(found)
                break
    return _unique(targets, importer)


# ----------------------------------------------------------------------------- Ruby


def resolve_ruby(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    name = imp.module if imp.module.endswith(".rb") else imp.module + ".rb"
    if imp.is_relative:
        local = join_relative(importer, name)
        return _unique([index.exact(local) if local else None], importer)
    return _unique([index.rooted(name, _RUBY_ROOTS)], importer)


# ----------------------------------------------------------------------------- Rust


def _rust_module_dir(importer: str) -> str:
    """Dossier des sous-modules d'un fichier (mod.rs/lib.rs/main.rs -> son propre dossier)."""
    folder, _, name = importer.rpartition("/")
    if name in {"mod.rs", "lib.rs", "main.rs"}:
        return folder
    stem = name.removesuffix(".rs")
    return f"{folder}/{stem}" if folder else stem


def _rust_candidates(path: str) -> list[str]:
    return [f"{path}.rs", f"{path}/mod.rs"]


def resolve_rust(imp: ImportStatement, importer: str, index: FileIndex) -> list[str]:
    segments = [seg for seg in imp.module.split("::") if seg]
    if not imp.is_relative or not segments:
        return []
    root = segments[0]
    module_dir = _rust_module_dir(importer)
    names = [name for name in imp.names if name != "*"]

    if root not in {"crate", "self", "super"}:  # `mod config;` -> sous-module voisin
        return _unique([index.first_exact(_rust_candidates(f"{module_dir}/{root}"))], importer)

    rest = segments[1:]
    if root == "super":
        base_dir, roots = posixpath.dirname(module_dir), ("",)
    elif root == "self":
        base_dir, roots = module_dir, ("",)
    else:
        base_dir, roots = "", _RUST_ROOTS
    prefix = (base_dir + "/" if base_dir else "") + "/".join(rest)
    prefix = prefix.rstrip("/")

    def find(path: str) -> str | None:
        return next(
            (hit for r in roots if (hit := index.first_exact(_rust_candidates(r + path)))), None
        )

    found = [find(f"{prefix}/{name}".lstrip("/")) for name in names]
    if not any(found):
        parts = prefix.split("/") if prefix else []
        while parts and not any(found):  # sinon on remonte au module englobant
            found = [find("/".join(parts))]
            parts.pop()
    return _unique(found, importer)


RESOLVERS: dict[str, Resolver] = {
    "python": resolve_python,
    "javascript": resolve_javascript,
    "typescript": resolve_javascript,
    "java": resolve_java,
    "c": resolve_c,
    "cpp": resolve_c,
    "csharp": resolve_csharp,
    "go": resolve_go,
    "php": resolve_php,
    "ruby": resolve_ruby,
    "rust": resolve_rust,
}


def resolve_import(
    language: str, imp: ImportStatement, importer: str, index: FileIndex
) -> list[str]:
    """Fichiers du projet visés par un import ([] si externe ou non résolu)."""
    resolver = RESOLVERS.get(language)
    return resolver(imp, normalize_path(importer), index) if resolver else []
