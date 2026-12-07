"""Tests de la résolution des imports vers les fichiers du projet."""

from src.analyzers.dependency.resolver import FileIndex, resolve_import
from src.core.models import ImportStatement


def imp(module, names=None, relative=False):
    return ImportStatement(module=module, line=1, names=names or [], is_relative=relative)


def resolve(language, importer, statement, files):
    return resolve_import(language, statement, importer, FileIndex(files))


def test_python_absolute_import_under_src_root():
    files = ["src/app/service.py", "src/app/repo.py"]
    assert resolve("python", "src/app/main.py", imp("app.repo"), files) == ["src/app/repo.py"]


def test_python_stdlib_import_is_external():
    files = ["src/utils/json.py"]  # un fichier du projet ne doit pas masquer la stdlib
    assert resolve("python", "src/main.py", imp("json"), files) == []


def test_python_relative_imports():
    files = ["pkg/a.py", "pkg/b.py", "pkg/sub/__init__.py", "pkg/sub/c.py"]
    assert resolve("python", "pkg/a.py", imp(".b", relative=True), files) == ["pkg/b.py"]
    assert resolve("python", "pkg/a.py", imp(".", ["b"], True), files) == ["pkg/b.py"]
    assert resolve("python", "pkg/sub/c.py", imp("..b", relative=True), files) == ["pkg/b.py"]
    assert resolve("python", "pkg/a.py", imp(".sub", ["c"], True), files) == [
        "pkg/sub/__init__.py",
        "pkg/sub/c.py",
    ]


def test_javascript_relative_and_index_resolution():
    files = ["src/a.ts", "src/util.ts", "src/lib/index.js", "src/old.ts"]
    assert resolve("typescript", "src/a.ts", imp("./util", relative=True), files) == ["src/util.ts"]
    assert resolve("javascript", "src/a.ts", imp("./lib", relative=True), files) == [
        "src/lib/index.js"
    ]
    assert resolve("typescript", "src/a.ts", imp("./old.js", relative=True), files) == [
        "src/old.ts"
    ]
    assert resolve("javascript", "src/a.ts", imp("lodash"), files) == []


def test_java_class_package_and_static_imports():
    files = [
        "src/main/java/com/acme/Repo.java",
        "src/main/java/com/acme/Utils.java",
        "src/main/java/com/acme/model/User.java",
    ]
    importer = "src/main/java/com/acme/App.java"
    assert resolve("java", importer, imp("com.acme", ["Repo"]), files) == [files[0]]
    assert resolve("java", importer, imp("com.acme", ["*"]), files) == [files[0], files[1]]
    assert resolve("java", importer, imp("com.acme.Utils", ["helper"]), files) == [files[1]]
    assert resolve("java", importer, imp("java.util", ["List"]), files) == []


def test_c_includes():
    files = ["src/main.c", "src/utils/helper.h", "include/config.h"]
    assert resolve("c", "src/main.c", imp("utils/helper.h", relative=True), files) == [files[1]]
    assert resolve("c", "src/main.c", imp("config.h", relative=True), files) == [files[2]]
    assert resolve("c", "src/main.c", imp("stdio.h"), files) == []


def test_csharp_namespace_maps_to_folder():
    files = ["Services/UserService.cs", "Services/Mailer.cs", "Program.cs"]
    result = resolve("csharp", "Program.cs", imp("App.Services"), files)
    assert result == ["Services/Mailer.cs", "Services/UserService.cs"]
    assert resolve("csharp", "Program.cs", imp("System.Linq"), files) == []


def test_go_import_path_maps_to_package_folder():
    files = ["cmd/main.go", "internal/db/db.go", "internal/db/db_test.go"]
    statement = imp("github.com/acme/app/internal/db")
    assert resolve("go", "cmd/main.go", statement, files) == ["internal/db/db.go"]
    assert resolve("go", "cmd/main.go", imp("fmt"), files) == []


def test_php_use_and_require():
    files = ["src/Models/User.php", "bootstrap.php", "src/Controller.php"]
    assert resolve("php", "src/Controller.php", imp("App\\Models", ["User"]), files) == [files[0]]
    assert resolve("php", "src/Controller.php", imp("../bootstrap.php", relative=True), files) == [
        "bootstrap.php"
    ]


def test_ruby_require_relative_and_lib():
    files = ["app/invoice.rb", "app/lib/helper.rb", "lib/tax.rb"]
    assert resolve("ruby", "app/invoice.rb", imp("lib/helper", relative=True), files) == [files[1]]
    assert resolve("ruby", "app/invoice.rb", imp("tax"), files) == ["lib/tax.rb"]
    assert resolve("ruby", "app/invoice.rb", imp("json"), files) == []


def test_rust_mod_and_crate_paths():
    files = ["src/main.rs", "src/config.rs", "src/utils/mod.rs", "src/utils/helper.rs"]
    assert resolve("rust", "src/main.rs", imp("config", relative=True), files) == [files[1]]
    assert resolve("rust", "src/main.rs", imp("crate::utils", ["helper"], True), files) == [
        "src/utils/helper.rs"
    ]
    assert resolve("rust", "src/utils/helper.rs", imp("super", ["*"], True), files) == [
        "src/utils/mod.rs"
    ]
    assert resolve("rust", "src/main.rs", imp("std::fmt", ["Display"]), files) == []


def test_unknown_language_resolves_to_nothing():
    assert resolve("cobol", "a.cbl", imp("X"), ["a.cbl"]) == []
