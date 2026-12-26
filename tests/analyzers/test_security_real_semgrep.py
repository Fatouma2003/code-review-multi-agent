"""Exécution RÉELLE de Semgrep avec des règles locales (hors ligne).

Ignoré si Semgrep n'est pas installé (pip install -e ".[security]").
"""

import pathlib

import pytest
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.comparison import compare_security
from src.analyzers.security.models import SecurityRules
from src.analyzers.security.semgrep_runner import semgrep_available, semgrep_executable
from src.core.schemas import RegressionStatus, Severity

RULES = pathlib.Path(__file__).resolve().parents[2] / "config" / "semgrep" / "local_rules.yaml"
HAS_SEMGREP = semgrep_available()

pytestmark = pytest.mark.skipif(not HAS_SEMGREP, reason="Semgrep non installé")


def test_executable_is_resolved():
    assert semgrep_executable()


def test_real_semgrep_second_occurrence_line_shift_and_secret():
    analyzer = SecurityAnalyzer(rules=SecurityRules(semgrep_configs=[str(RULES)]))
    base = {"app.py": "import subprocess\n\ndef run(cmd):\n    subprocess.run(cmd, shell=True)\n"}
    head = {
        "app.py": (
            "# ajouté\nimport subprocess\n\ndef run(cmd):\n    subprocess.run(cmd, shell=True)\n\n"
            "def run2(cmd):\n    subprocess.call(cmd, shell=True)\n\n"
            'KEY = "AKIAABCDEFGHIJKLMNOP"\n'
        )
    }
    result = compare_security(base, head, analyzer, {"app.py"})
    by_line = {f.line: f for f in result.findings}
    assert by_line[5].status == RegressionStatus.EXISTING  # décalée d'une ligne : préexistante
    assert by_line[8].status == RegressionStatus.NEW  # 2e occurrence : n'est plus masquée
    assert by_line[10].status == RegressionStatus.NEW
    assert by_line[10].severity == Severity.CRITICAL  # secret, confiance HIGH
    assert result.analysis_errors == []

def test_real_semgrep_extended_local_rules_cover_common_weaknesses():
    analyzer = SecurityAnalyzer(rules=SecurityRules(semgrep_configs=[str(RULES)]))
    files = {
        "sql.py": 'def get(cursor, user_id):\n    cursor.execute("SELECT * FROM users WHERE id = %s" % user_id)\n',
        "pickle_load.py": "import pickle\n\ndef load(data):\n    return pickle.loads(data)\n",
        "yaml_load.py": "import yaml\n\ndef load(data):\n    return yaml.load(data)\n",
        "weak_hash.py": "import hashlib\n\ndef h(value):\n    return hashlib.md5(value).hexdigest()\n",
        "tls_off.py": "import requests\n\ndef get(url):\n    return requests.get(url, verify=False)\n",
        "os_call.py": "import os\n\ndef run(cmd):\n    os.system(cmd)\n",
        "exec_call.py": "def run(code):\n    exec(code)\n",
        "secret.py": 'KEY = "-----BEGIN RSA PRIVATE KEY-----\\nMIIE..."\n',
        "clean.py": (
            "import hashlib\nimport subprocess\nimport yaml\n\n"
            "def run(args, data, value):\n"
            "    parsed = yaml.safe_load(data)\n"
            "    digest = hashlib.sha256(value).hexdigest()\n"
            "    return subprocess.run(args, check=True), parsed, digest\n"
        ),
    }
    result = analyzer.analyze(files)
    assert result.analysis_errors == []
    by_file = {}
    for finding in result.findings:
        by_file.setdefault(finding.file, []).append(finding)

    assert [f.category for f in by_file["sql.py"]] == ["injection"]
    assert [f.category for f in by_file["pickle_load.py"]] == ["deserialization"]
    assert [f.category for f in by_file["yaml_load.py"]] == ["deserialization"]
    assert [f.category for f in by_file["weak_hash.py"]] == ["cryptography"]
    assert [f.category for f in by_file["tls_off.py"]] == ["insecure_configuration"]
    assert [f.category for f in by_file["os_call.py"]] == ["injection"]
    assert [f.category for f in by_file["exec_call.py"]] == ["injection"]
    assert [f.severity for f in by_file["secret.py"]] == [Severity.CRITICAL]
    assert "clean.py" not in by_file
