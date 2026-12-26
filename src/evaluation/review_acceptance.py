"""Recette automatique d'un dossier de rapports de revue (hors workflow).

Vérifie qu'une revue est complète et cohérente : constats expliqués, recommandations présentes,
synthèse exploitable, couverture, décision conforme aux faits, et — pour le dépôt de démonstration —
que les constats attendus sont bien retrouvés. Ne contrôle PAS la justesse d'une phrase rédigée par
le LLM : seulement la présence, la cohérence et le respect des faits.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.agents.synthesizer_agent.facts import SEVERITY_ORDER
from src.analyzers.security.analysis import DEFAULT_RECOMMENDATION

PASS, FAIL, WARN, INFO = "PASS", "FAIL", "WARN", "INFO"
AGENTS = ("dependency", "debt", "security")
ACTIVE = {"NEW", "MODIFIED"}

# Vérité terrain du dépôt de démonstration (scripts/make_demo_pr_repo.py).
# (agent, statut, fragment du titre ou de la catégorie, fragment du fichier)
DEMO_EXPECTED: dict[int, list[tuple[str, str, str, str]]] = {
    1: [
        ("security", "NEW", "shell", "shop/export.py"),
        ("security", "NEW", "eval", "shop/export.py"),
        ("debt", "NEW", "classify", "shop/export.py"),
    ],
    2: [("debt", "EXISTING", "legacy_discount", "shop/pricing.py")],
    3: [("security", "EXISTING", "shell", "shop/helpers.py")],
    4: [("dependency", "NEW", "circular", "shop/")],
    5: [("security", "FIXED", "shell", "shop/utils.py")],
    6: [
        ("security", "NEW", "shell", "shop/export.py"),
        ("security", "NEW", "eval", "shop/export.py"),
        ("security", "FIXED", "shell", "shop/utils.py"),
        ("security", "EXISTING", "eval", "shop/legacy.py"),
        ("debt", "NEW", "classify", "shop/export.py"),
        ("debt", "EXISTING", "legacy_discount", "shop/pricing.py"),
        ("dependency", "NEW", "circular", "shop/"),
    ],
}
DEMO_FORBIDDEN_STATUSES: dict[int, set[str]] = {2: {"NEW", "FIXED"}, 3: {"NEW", "FIXED"}}


@dataclass
class Check:
    id: str
    label: str
    status: str
    detail: str = ""


def load_reports(directory: str | Path) -> dict[str, dict]:
    directory = Path(directory)
    reports = {}
    for name in (*AGENTS, "synthesis"):
        matches = sorted(directory.glob(f"{name}_*.json"))
        if matches:
            reports[name] = json.loads(matches[0].read_text(encoding="utf-8"))
    return reports


def _findings(reports: dict, agent: str) -> list[dict]:
    report = reports.get(agent, {})
    inner = report.get("result", report) if agent == "dependency" else report
    return list(inner.get("findings", []))


def _text(value) -> str:
    return str(value or "").strip()


def check_review(
    reports: dict[str, dict], mode: str = "llm", demo_pr: int | None = None
) -> list[Check]:
    """`mode` : « llm » (revue complète) ou « offline » (--no-llm : constats seuls)."""
    checks: list[Check] = []

    def add(cid, label, ok, detail="", warn_only=False):
        status = PASS if ok else (WARN if warn_only else FAIL)
        checks.append(Check(cid, label, status, "" if ok else detail))

    missing = [n for n in (*AGENTS, "synthesis") if n not in reports]
    add("C01", "Les 4 rapports sont présents", not missing, f"manquants : {missing}")
    if missing:
        return checks

    synthesis = reports["synthesis"].get("result", {})
    degraded = reports["synthesis"].get("degraded_agents", [])
    # Les avis « Interprétation LLM indisponible » sont comptés par C02 ; C03 ne vise que Semgrep.
    security_errors = [
        e
        for e in reports["security"].get("analysis_errors", [])
        if "Interprétation LLM" not in str(e)
    ]
    findings = {a: _findings(reports, a) for a in AGENTS}
    active = [(a, f) for a, items in findings.items() for f in items if f.get("status") in ACTIVE]

    if mode == "offline":
        # Dépendances n'appelle pas le LLM sans constat : il reste « completed » dans ce cas.
        # Les clés de rapport (« debt ») diffèrent des noms d'agents du workflow.
        workflow_names = {"dependency": "dependency", "debt": "technical_debt",
                          "security": "security"}  # fmt: skip
        dependency_needs_llm = bool(findings["dependency"])
        expected_degraded = [
            workflow_names[a] for a in AGENTS if a != "dependency" or dependency_needs_llm
        ]
        missing_degraded = [a for a in expected_degraded if a not in degraded]
        add(
            "C02",
            "Agents nécessitant le LLM dégradés (mode sans LLM)",
            not missing_degraded,
            f"dégradés : {degraded} ; attendus : {expected_degraded}",
        )
        coverage = {c["agent"]: c["status"] for c in synthesis.get("agent_coverage", [])}
        expected_coverage = {
            workflow_names[a]: (
                "partial" if a != "dependency" or dependency_needs_llm else "completed"
            )
            for a in AGENTS
        }
        add(
            "C03",
            "Couverture cohérente (partielle si LLM indisponible)",
            coverage == expected_coverage,
            f"obtenue : {coverage} ; attendue : {expected_coverage}",
        )
        add(
            "C04",
            "Décision jamais « acceptable » sans LLM",
            synthesis.get("decision") != "acceptable",
            str(synthesis.get("decision")),
        )
        add(
            "C05",
            "Synthèse de repli déterministe signalée",
            any("repli déterministe" in x for x in synthesis.get("limitations", [])),
            "mention absente des limitations",
        )
    else:
        add(
            "C02",
            "Aucun agent dégradé (le LLM a répondu partout)",
            not degraded,
            f"dégradés : {degraded}",
        )
        add(
            "C03",
            "Semgrep sans erreur d'analyse",
            not security_errors,
            "; ".join(map(str, security_errors))[:300],
        )

        # Explications : tout constat non préexistant doit être expliqué.
        for cid, agent in (("C04", "dependency"), ("C05", "debt"), ("C06", "security")):
            todo = [f for f in findings[agent] if f.get("status") != "EXISTING"]
            absent = [f["id"] for f in todo if not _text(f.get("explanation"))]
            add(
                cid,
                f"{agent} : chaque constat non préexistant est expliqué",
                not absent,
                f"sans explication : {absent[:5]}",
            )
            if todo and not absent:
                short = [f["id"] for f in todo if len(_text(f.get("explanation"))) < 40]
                add(
                    f"{cid}b",
                    f"{agent} : explications substantielles (≥ 40 car.)",
                    not short,
                    f"trop courtes : {short[:5]}",
                    warn_only=True,
                )

        for agent in AGENTS:
            unlocated = []
            for f in findings[agent]:
                if f.get("status") == "EXISTING" or not _text(f.get("explanation")):
                    continue
                text = _text(f.get("explanation")).lower()
                base = _text(f.get("file")).replace("\\", "/").split("/")[-1].lower()
                symbol = _text(f.get("title")).split(":")[-1].strip().lower()
                if (base and base in text) or (symbol and len(symbol) > 3 and symbol in text):
                    continue
                unlocated.append(f.get("id"))
            add(
                f"C16-{agent}",
                f"{agent} : l'explication cite le fichier ou l'élément concerné",
                not unlocated,
                f"explications sans repère : {unlocated[:5]}",
                warn_only=True,
            )

        # Recommandations de correction.
        absent = [f["id"] for a, f in active if not _text(f.get("recommendation"))]
        add(
            "C07",
            "Chaque constat NEW/MODIFIED a une recommandation",
            not absent,
            f"sans recommandation : {absent[:5]}",
        )
        generic = [
            f["id"]
            for f in findings["security"]
            if f.get("status") in ACTIVE
            and _text(f.get("recommendation")) == DEFAULT_RECOMMENDATION
        ]
        add(
            "C08",
            "Recommandations de sécurité spécifiques (non génériques)",
            not generic,
            f"génériques : {generic[:5]}",
            warn_only=True,
        )

        # Synthèse rédigée.
        summary = _text(synthesis.get("executive_summary"))
        add(
            "C09",
            "Résumé exécutif présent et développé (≥ 80 car.)",
            len(summary) >= 80,
            f"{len(summary)} caractères",
        )
        if active:
            add(
                "C10",
                "Recommandations globales présentes",
                bool(synthesis.get("recommendations")),
                "liste vide alors que des constats NEW/MODIFIED existent",
            )
            bad = [
                c.get("title")
                for c in synthesis.get("correlated_findings", [])
                if c.get("status") in {"new", "modified"}
                and not (_text(c.get("recommendation")) and _text(c.get("impact")))
            ]
            add(
                "C11",
                "Constats corrélés NEW/MODIFIED : impact et recommandation",
                not bad,
                f"incomplets : {bad[:5]}",
            )
        coverage = {c["agent"]: c["status"] for c in synthesis.get("agent_coverage", [])}
        add(
            "C12",
            "Couverture complète des 3 agents",
            set(coverage.values()) == {"completed"} and len(coverage) == 3,
            str(coverage),
        )
        fixed = [f for a in AGENTS for f in findings[a] if f.get("status") == "FIXED"]
        if fixed:
            mentioned = any(
                c.get("status") == "fixed" for c in synthesis.get("correlated_findings", [])
            ) or bool(synthesis.get("strengths"))
            add(
                "C13",
                "Les constats corrigés sont mentionnés dans la synthèse",
                mentioned,
                "ni correlated_findings « fixed » ni strengths",
                warn_only=True,
            )

    # --- localisation : « où le problème a été trouvé » (tous modes) ---
    located = [(a, f) for a in AGENTS for f in findings[a] if f.get("status") != "EXISTING"]
    no_file = [f.get("id") for _, f in located if not _text(f.get("file"))]
    add(
        "C14",
        "Chaque constat non préexistant indique son fichier",
        not no_file,
        f"sans fichier : {no_file[:5]}",
    )
    no_line = [
        f.get("id") for a, f in located if a in {"debt", "security"} and f.get("line") is None
    ]
    add(
        "C14b",
        "Dette et sécurité : chaque constat indique sa ligne",
        not no_line,
        f"sans ligne : {no_line[:5]}",
    )
    shown = [
        c
        for c in synthesis.get("correlated_findings", [])
        if c.get("status") in {"new", "modified", "fixed"}
    ]
    no_where = [c.get("title") for c in shown if not c.get("files")]
    add(
        "C15",
        "Synthèse : chaque constat corrélé indique ses fichiers",
        not no_where,
        f"sans fichier : {no_where[:5]}",
    )
    no_exact = [
        c.get("title")
        for c in shown
        if not any(":" in str(e) and "Emplacement" in str(e) for e in c.get("evidence", []))
    ]
    add(
        "C15b",
        "Synthèse : emplacement précis (fichier:ligne) dans les preuves",
        not no_exact,
        f"sans emplacement précis : {no_exact[:5]}",
        warn_only=True,
    )

    # --- cohérence avec les faits (tous modes) ---
    correlated = synthesis.get("correlated_findings", [])
    covered_ids = {i for c in correlated for i in c.get("finding_ids", [])}
    covered_titles = {
        (_text(c.get("title")).lower(), f) for c in correlated for f in c.get("files", [])
    }
    uncovered = [
        f.get("title")
        for _, f in active
        if SEVERITY_ORDER.get(str(f.get("severity", "")).lower(), 0) >= 1
        and f.get("id") not in covered_ids
        and (_text(f.get("title")).lower(), f.get("file")) not in covered_titles
    ]
    add(
        "C20",
        "Tout constat NEW/MODIFIED ≥ medium figure dans la synthèse",
        not uncovered,
        f"absents : {uncovered[:5]}",
    )
    counts = {
        s: sum(1 for c in correlated if c.get("status") == s)
        for s in ("new", "modified", "existing", "fixed")
    }
    consistent = synthesis.get("total_findings") == len(correlated) and all(
        synthesis.get(f"{s}_findings") == n for s, n in counts.items()
    )
    add("C21", "Compteurs cohérents avec la liste corrélée", consistent, f"liste : {counts}")
    blocking = [f for _, f in active if str(f.get("severity", "")).lower() in {"high", "critical"}]
    if blocking:
        add(
            "C22",
            "Constat grave NEW/MODIFIED => décision non « acceptable »",
            synthesis.get("decision") != "acceptable",
            str(synthesis.get("decision")),
        )

    # --- vérité terrain du dépôt de démonstration ---
    if demo_pr is not None:
        for agent, status, fragment, file_part in DEMO_EXPECTED[demo_pr]:
            hit = [
                f for f in findings[agent]
                if f.get("status") == status
                and (fragment in _text(f.get("title")).lower() or fragment in _text(f.get("category")).lower())  # noqa: E501
                and file_part in _text(f.get("file"))
            ]  # fmt: skip
            add(
                f"D-{agent}-{status}-{fragment}",
                f"PR {demo_pr} : {agent} {status} « {fragment} » attendu",
                bool(hit),
                "non retrouvé",
            )
        forbidden = DEMO_FORBIDDEN_STATUSES.get(demo_pr, set())
        bad = [
            (a, f.get("status"), f.get("title"))
            for a in AGENTS
            for f in findings[a]
            if f.get("status") in forbidden
        ]
        if forbidden:
            add(
                f"D-interdits-{demo_pr}",
                f"PR {demo_pr} : aucun constat {sorted(forbidden)} inattendu",
                not bad,
                str(bad[:5]),
            )

    checks.append(
        Check("I01", "Propositions de correction en code (diff/extrait)", INFO,
              "non produites par cette version : recommandations textuelles uniquement")
    )  # fmt: skip
    return checks


def exit_code(checks: list[Check]) -> int:
    return 1 if any(c.status == FAIL for c in checks) else 0
