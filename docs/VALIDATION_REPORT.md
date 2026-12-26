# Rapport de validation — état réel au 2026-12-25

Ce rapport remplace la validation précédente (chemins `/home/claude`) et ne contient que des résultats
de commandes réellement exécutées dans l'environnement Windows du projet. Aucune clé, aucun token,
aucune valeur du `.env` n'y est reproduit.

## 1. Environnement de validation

| Élément | Valeur observée |
|---|---|
| OS / shell | Windows 10.0.26300, Git Bash |
| Python | 3.12 dans `.venv/Scripts/python.exe` (Windows, encodage console par défaut cp1252) |
| Dépendances clés | Flask 3.1.3, pyarrow 27.0.0, Ruff 0.7.8, Semgrep 1.190.0 (`.venv/Scripts/semgrep.exe`), google-genai, langgraph |
| Docker | CLI 29.2.0 / Compose v5.0.2, démon **démarré et joignable** (2026-12-25) ; aucun nettoyage/suppression |
| `swebench` | `swebench==5.0.2` installé dans **`.venv-swebench/`** isolé ; le `.venv/` du projet n'a pas été modifié |
| Ressources | disque D: 165 Go libres (contrôle `--check-env`) ; RAM machine 15,7 Go observés au total |
| Données | archives CodeReviewer et Parquet SWE-bench locales, non modifiées ; sous-ensembles lus en flux dans `workspaces/eval/` |

Lors des premiers essais, le modèle configuré dans `.env` était `gemini-3.8-flash`, alors
**indisponible** (504 `DEADLINE_EXCEEDED` à 30 s, puis 503 `UNAVAILABLE` à 60 s). Le `.env` actuel
pointe sur `gemini-3.5-flash-lite` (vérifié sans afficher les clés) : la revue
`reports/real/test_llm_configured` a réussi sans surcharge de commande (3 appels, 0 agent dégradé,
check 19/0/0). `gemini-2.5-flash` a renvoyé 404.

## 2. Synthèse des validations

| Domaine | Commande / preuve | Résultat réel | Statut |
|---|---|---|---|
| Tests complets | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` | `503 passed in 557.57s (0:09:17)` — 0 échec, 0 skip (exécution parallèle au smoke réel Semgrep) | OK |
| Lint | `python -m ruff check .` | `All checks passed!` (code 0) | OK |
| Compilation / imports | `python -m compileall -q src scripts tests config` + 11 imports clés | code 0, 11 modules importés | OK |
| Sécurité locale Semgrep | `python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict` | 13 règles : 12 extraits vulnérables détectés, `clean.py` propre | OK |
| Revue sans LLM | `python -m scripts.run_full_review --pr .../pull/1 --no-llm --output reports/real/final_no_llm` | 4 rapports + index, décision `human_review_required`, check 11 réussis / 0 avert. / 0 échec | OK |
| Revue LLM bornée (repli) | `LLM_MODEL=gemini-3.5-flash-lite python -m scripts.run_full_review --pr .../pull/1 --max-llm-calls 6 --output reports/real/llm_bounded` | 3 appels LLM, 0 agent dégradé, check 19 réussis / 0 avert. / 0 échec | OK (modèle de repli) |
| Revue LLM modèle configuré actuel | `python -m scripts.run_full_review --pr .../pull/1 --max-llm-calls 6 --output reports/real/test_llm_configured` | 3 appels LLM, 0 agent dégradé, check 19 réussis / 0 avert. / 0 échec | OK (modèle `.env` actuel) |
| Interface Flask | `python scripts/run_ui.py --host 127.0.0.1 --port 5055` + requêtes HTTP + `tests/ui/test_app.py` | `GET /` 200 avec CSP et `X-Frame-Options: DENY` ; POST invalide 400 ; `GET /reviews` 200 ; 23 tests historiques, 47 tests UI au total avec les 12 tests du pipeline | OK |
| Tableau de bord Flask des benchmarks | `tests/ui/test_benchmarks.py` (12 tests, 47 tests UI au total) + vérification navigateur intégré (snapshot d'accessibilité) | `/benchmarks`, `/benchmarks/cls`, `/benchmarks/swebench/swebench_static` rendus avec valeurs persistées ; traversée/erreurs/vides/partiels couverts | OK (structurel, sans capture visuelle) |
| Pipeline automatique post-revue | `tests/ui/test_dataset_pipeline.py` (12 tests) + smoke réel local (5 échantillons) | cinq tâches séquentielles après revue, verrou entre jobs, rapports dédiés `reports/eval/`, journaux masqués, échec isolé ; résultats réels ci-dessous | OK (local) |
| CodeReviewer MSG | `reports/eval/codereviewer_msg/` (rejoué `--from-results`) | 30 échantillons, 3 associations rejetées motivées, 0 appariée, 0 ambiguë, 1 réf. adressable, par agent persisté, rappel 0,000 | OK (local) |
| CodeReviewer CLS | `reports/eval/codereviewer_cls/` | 30 échantillons, TP 6 / FP 3 / FN 9 / TN 12, F1 0,500, MCC 0,218 ; définitions, ablations réelles (sans `technical_debt` F1 `None`), sous-groupes, bootstrap | OK (local) |
| CodeReviewer REF | `reports/eval/codereviewer_ref/` et `..._ref_llm/` | déterministe : 30 `no_change`, syntaxe 28/30, dimensions séparées, tests fonctionnels indisponibles ; LLM borné 3 (ancien schéma) : 1 `ok`, 1 `no_change`, 1 `invalid_edit` | OK (local) |
| CodeReviewer MSG (200) | `reports/eval/codereviewer_msg_200/` (rejoué) | 200 chargés/utilisables, 0 exclusion, 0 erreur agent, 73 constats, 73 associations rejetées motivées, 0 appariée, 16 réf. adressables / 184 non adressables, par agent persisté, rappel 0,000 | OK (local) |
| CodeReviewer CLS (200) | `reports/eval/codereviewer_cls_200/` | 200 évalués, 0 exclusion, 0 erreur agent ; TP 16 / FP 20 / FN 88 / TN 76 ; exactitude 0,460, précision 0,444, rappel 0,154, F1 0,229, MCC −0,071 ; baseline F1 0,684 | OK (local) |
| CodeReviewer REF (200) | `reports/eval/codereviewer_ref_200/` | 200 `no_change`, 0 valide, syntaxe 188/200 valide (0,940), 0 exact, similarité moyenne 0,987 | OK (local) |
| SWE-bench diagnostic | `reports/eval/swebench_diagnosis/results.json` (Sécurité activée, règles locales étendues) | 5 instances, 0 échec, 0 erreur agent, rappel reverse 0,0, fausses alarmes forward 0,2, J = −0,2 | OK (local) |
| SWE-bench génération/statique | `reports/eval/swebench_resolution/` et `..._static/` (combiné au harness) | 4 patchs générés, 1 vide, 4 applicables, 4 syntaxe valide, 2 dans le périmètre ; états distincts : 4 exécutés, 1 passé, 3 échecs, 1 `resolved_confirmed`, 4 `resolution_not_confirmed`, 0 `validation_unavailable` ; taux tests passés 0,250, résolution officielle 0,200 | OK (local) |
| SWE-bench harness officiel | `reports/eval/swebench_resolution_harness/` (Docker, `swebench 5.0.2`) | 5 soumis, 4 jugés, **1 résolu** (`pallets__flask-4169`), 3 non résolus, 1 patch vide, 0 erreur | OK (sous-ensemble de 5) |

## 3. Tests automatisés

### 3.1 Exécution finale

Commande : `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` (inclut les tests
d'intégration réels avec Semgrep local, les scénarios de PR démo A–F et l'interface Flask :
23 historiques + 12 tableau de bord + 12 pipeline, soit 47 tests UI).

Résultat final : **503 passed in 557.57s (0:09:17)** — 0 échec, 0 skip (exécution du 2026-12-25,
réalisée en parallèle du smoke réel Semgrep, d'où un temps plus long que l'exécution isolée
précédente de 489 tests en 221,32 s).

### 3.2 Première passe et corrections justifiées

La première exécution complète a donné **446 passés, 2 échecs** :

1. `tests/datasets/test_scripts_smoke.py::test_resolution_script_check_env_reports_without_crashing` :
   le helper `subprocess.run(..., text=True)` décodait en cp1252 une sortie forcée en UTF-8 par la
   variable externe `PYTHONIOENCODING`. Correction du helper de test uniquement (encodage UTF-8
   explicite pour le sous-processus et le décodage). Aucun changement du script testé.
2. `tests/integration/test_demo_pr_expected_results.py::test_offline_mode_marks_coverage_partial_and_never_acceptable` :
   l'ancienne attente exigeait que les trois agents soient `partial` et dégradés. En réalité, sur la
   PR 5, l'agent Dépendances ne produit aucun constat et ne requiert aucun appel LLM : il termine
   `completed` (statut déjà attendu par le contrôleur `src/evaluation/review_acceptance.py` et observé
   sur la revue réelle sans LLM). Le test a été renommé et ses assertions ajustées pour vérifier
   exactement : `dependency=completed`, `technical_debt=partial`, `security=partial`,
   `decision != acceptable`, dégradés `security` et `technical_debt`. Le comportement produit n'a pas
   été modifié et aucune régression n'est masquée.

Après ces deux corrections, les deux tests ciblés passent (`2 passed in 37.61s`) et la suite complète a
été relancée.

### 3.3 Couverture des tests

La suite inclut : redaction et logs, analyseurs (dont Semgrep réel), agents, services, workflow et
résilience, budget, rapports, interface Flask, indépendance modules, datasets CodeReviewer et
SWE-bench, ainsi qu'un test de non-régression Windows du wrapper du harness (LF pour `eval.sh`,
UTF-8 pour `test_output.txt`). Les tests d'intégration Semgrep ne sont plus silencieusement ignorés
sous Windows : la détection utilise `semgrep_available()` (prend en compte `semgrep.exe`).

## 4. Lint, compilation et imports

- `python -m ruff check .` → `All checks passed!` (code 0, après correction d'un tri d'imports dans
  `tests/ui/test_app.py` et exclusion de `.venv-swebench` dans `pyproject.toml`).
- `python -m compileall -q src scripts tests config` → code 0.
- Import réel de 11 modules clés (`redaction`, `workflow`, `ui`, `ui.app`, `ui.jobs`, `pipeline.dataset_suite`,
  `evaluate_msg`, `evaluate_cls`, `evaluate_ref`, `refinement`, `offline_eval`) → OK.

## 5. Validations fonctionnelles réelles

### 5.1 Sécurité locale (Semgrep hors ligne, règles étendues)

`python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict` (code 0) :
13 règles locales, **12 extraits vulnérables détectés** et `clean.py` sans constat :

- `shell_true.py`, `eval_input.py`, `exec_input.py`, `os_system.py`, `sql_format.py`,
  `pickle_loads.py`, `yaml_load.py`, `tls_off.py`, `ssl_unverified.py` → HIGH ;
- `weak_hash.py` (MD5) → MEDIUM ;
- `aws_key.py`, `private_key.py` → CRITICAL (confiance HIGH, escalade secret) ;
- `clean.py` → aucun constat.

Les règles locales couvrent désormais au-delà des 3 motifs initiaux (injection de commande,
`eval`/`exec`, SQL par formatage, désérialisation pickle/YAML, hachage faible, TLS non vérifié,
secrets AWS/clé privée), mais restent un socle heuristique hors ligne et non les packs complets
`p/security-audit`/`p/secrets` : l'absence d'alerte ne prouve pas l'absence de vulnérabilité.

Profil non local réellement testé (réseau disponible) :
- packs du registre seuls (`--config p/security-audit --config p/secrets --config p/python`) :
  détectés = `shell_true`, `eval_input`, `exec_input`, `aws_key`, `pickle_loads`, `weak_hash`,
  `tls_off`, `ssl_unverified` ; **non détectés sur ces extraits** = `os_system`, `private_key`,
  `sql_format`, `yaml_load` ; `clean.py` propre ; `--strict` renvoie code 2. Les packs ne sont donc
  pas un sur-ensemble automatique des règles locales sur ces motifs.
- profil combiné (`local_rules.yaml` + `p/security-audit` + `p/secrets` + `p/python`) : **12/12
  détectés**, `clean.py` propre, `--strict` code 0. Les motifs communs produisent des alertes
  dupliquées (même ligne, libellés différents : par exemple MD5 ou `pickle`).
- PR réelle `Cubic#1` en mode hors ligne avec ce profil combiné
  (`reports/real_pr/cubic1_offline_registry`, check offline 12/0/0) : 15 constats Sécurité
  (9 FIXED, 6 EXISTING MD5 dupliqués par les deux sources), dont `pickle.dumps` à
  `constructor.py:1567` détecté par le registre en plus des 7 FIXED des règles locales seules.
  Le profil par défaut reste local pour les tests hors ligne ; les packs du registre s'activent
  explicitement via `SEMGREP_CONFIGS` ou `--semgrep-config`.

### 5.2 Revue réelle sans LLM

PR réelle : `https://github.com/cmolloja01/python_scripts/pull/1`.
Commande : `python -m scripts.run_full_review --pr https://github.com/cmolloja01/python_scripts/pull/1 --no-llm --output reports/real/final_no_llm`.

- 4 rapports produits : `dependency`, `debt`, `security`, `synthesis` + index `review_*.json` ;
  `llm_calls = 0` (compteur et quota restent à zéro : `OfflineLLM` ne consomme aucune tentative).
- 1 constat Sécurité préexistant HIGH (`subprocess shell true`, `app.py`), 0 nouveau.
- Agents `technical_debt` et `security` dégradés (LLM hors ligne), `dependency` `completed` (0 constat,
  aucun appel LLM requis) ; décision `human_review_required` par repli déterministe.
- `python scripts/check_review_report.py --dir reports/real/final_no_llm --mode offline` :
  **11 réussis, 0 avertissement, 0 échec** (code 0).

### 5.3 Revue réelle LLM bornée (modèle de repli)

Commande : `LLM_MODEL=gemini-3.5-flash-lite python -m scripts.run_full_review --pr https://github.com/cmolloja01/python_scripts/pull/1 --output reports/real/llm_bounded --max-llm-calls 6`.

- Budget planifié : requis `{dependency: 0, technical_debt: 1, security: 1, synthesizer: 1}`, disponible
  6, financés `security`, `technical_debt`, `synthesizer`, aucun non financé.
- **3 appels LLM utilisés** (plafond 6 respecté) ; 0 agent dégradé, 0 erreur agent ; couverture des
  3 agents `completed` ; décision `acceptable`, risque `low`.
- Le constat préexistant de sécurité n'est pas envoyé au LLM (`LLM_EXPLAIN_EXISTING=false`) et aucune
  explication n'est inventée pour lui ; les résumés d'agents et la synthèse exécutive proviennent du
  LLM (synthèse en français, citant `app.py:26` et le risque préexistant).
- `python scripts/check_review_report.py --dir reports/real/llm_bounded` (mode LLM) :
  **19 réussis, 0 avertissement, 0 échec** (code 0). L'information I01 rappelle que les correctifs en
  code ne sont pas produits par cette version.
- Ce résultat valide le chemin LLM réel avec le **modèle de repli**, pas avec `gemini-3.8-flash`.
- Deuxième exécution réelle avec le `.env` actuel (`reports/real/test_llm_configured`, commande sans
  surcharge `LLM_MODEL`) : 3 appels LLM / plafond 6, 0 agent dégradé, 3 agents `completed`, décision
  `acceptable` (1 constat préexistant HIGH non introduit par la PR), check LLM **19 réussis, 0
  avertissement, 0 échec**. Les compteurs de synthèse et la liste corrélée sont cohérents
  (`total_findings=existing_findings=1`).

### 5.4 Interface Flask

- Serveur local lancé (`scripts/run_ui.py --host 127.0.0.1 --port 5055`) : `GET /` → 200, formulaire
  présent, en-tête CSP présent, `X-Frame-Options: DENY` ; `POST /reviews` avec URL invalide → 400 sans
  création de job ; `GET /reviews` → 200.
- `tests/ui/test_app.py` : 23 tests (soumission, réponse immédiate, suivi, rapports, téléchargement
  sécurisé, conflits, reprise après interruption, masquage des secrets) — tous verts dans la suite
  complète.
- Serveur de développement local sans authentification : ne pas l'exposer publiquement.

### 5.5 Validation sur des PR GitHub réelles (avant les datasets)

Six PR publiques réelles ont été revues en mode `--no-llm` (0 appel LLM, sorties dans
`reports/real_pr/`), puis trois d'entre elles en mode LLM borné. Les constats principaux ont été
confrontés au diff et aux commits réels sans exposer aucun token.

| PR réelle | Constats déterministes principaux | Contrôle offline |
|---|---|---|
| `ashishsinghbora/Void#15` | FIXED HIGH `subprocess shell true` (`telegram/handlers/shell_handlers.py:86`) ; debt NEW/MODIFIED/EXISTING (complexité, fonction longue, duplication) | 12/0/0 |
| `PDasilva22/warden-template#1` | FIXED HIGH `eval usage` (`src/warden/core/policy.py:149`) ; 3 NEW debt (`_check_node` complexité 14, `_eval_node` complexité 23 et 62 lignes) | 12/0/0 |
| `project-lambda-zero/audit-mcp#2` | FIXED HIGH `eval usage` (`src/audit_mcp/source_search.py:128`) ; NEW complexité `_evaluate_constant_node` ; MODIFIED `large_class SourceSearcher` ; 3 EXISTING | 11/0/0 |
| `jberteaud/pinky#6` | MODIFIED HIGH `circular_dependency` : cycle étendu de 2 à 5 fichiers (`_gaussian.py` -> `api.py`) | 12/0/0 |
| `TNO/Renaissance.Py#141` | EXISTING LOW `circular_dependency` (cycle préexistant inchangé) + UNKNOWN LOW `change_impact` | 11/0/0 |
| `algodelinux/Cubic#1` | 7 FIXED HIGH (6 `os.system`, 1 `pickle.loads`) + 3 EXISTING MEDIUM MD5 ; dette 5 NEW / 5 MODIFIED / 123 EXISTING | 12/0/0 |

Vérification de vérité terrain : `warden-template#1` remplace réellement `eval()` par un interpréteur
AST (diff `+324/-14`), ce qui crée les deux fonctions complexes signalées ; `pinky#6` ajoute l'import
runtime `from pinky.api import Pinky` dans `_gaussian.py`, faisant passer la composante fortement
connexe de 2 fichiers (BASE) à 5 fichiers (HEAD), malgré son titre « Fix circular import ».
`Renaissance.Py#141` déplace un import sous `TYPE_CHECKING`, mais l'analyseur compte encore cet import
comme une arête : aucune correction n'est créditée (limite connue, le cycle SCC préexistant reste
identique par ailleurs). Pour `Cubic#1`, le diff remplace réellement 6 appels `os.system` par
`subprocess.Popen` (4 dans `navigator.py`, 2 dans `file_utilities.py`) et `pickle.loads` par JSON
dans `constructor.py` ; les 3 usages MD5 préexistants de `file_utilities.py` sont signalés
`EXISTING`. Ces constats valident les nouvelles règles locales `os.system`, `pickle` et MD5.

Revues LLM réelles bornées :
- `python -m scripts.run_full_review --pr https://github.com/PDasilva22/warden-template/pull/1 --max-llm-calls 8 --output reports/real_pr/warden1_llm` : 3 appels LLM, 0 agent dégradé, décision `changes_required`, risque `high` ; les 3 constats NEW et le constat FIXED sont expliqués ; `check_review_report.py --mode llm` → **25 réussis, 0 avertissement, 0 échec**.
- `python -m scripts.run_full_review --pr https://github.com/jberteaud/pinky/pull/6 --max-llm-calls 6 --output reports/real_pr/pinky6_llm` : 4 appels LLM, 0 agent dégradé, décision `changes_required`, risque `high` ; l'explication du cycle étendu cite les 5 fichiers ; `check_review_report.py --mode llm` → **23 réussis, 0 avertissement, 0 échec**.
- `python -m scripts.run_full_review --pr https://github.com/algodelinux/Cubic/pull/1 --max-llm-calls 8 --output reports/real_pr/cubic1_llm` : **3 appels LLM**, 0 agent dégradé, décision `changes_required`, risque `high` ; les 7 constats Sécurité `FIXED` (dont `pickle.loads`) sont expliqués avec recommandations spécifiques, les 5 NEW et 5 MODIFIED de dette sont expliqués et corrélés (total 17 constats corrélés : 5 NEW, 5 MODIFIED, 7 FIXED) ; la synthèse cite les 7 corrections de sécurité. `check_review_report.py --mode llm` → **25 réussis, 0 avertissement, 0 échec**. Les 3 MD5 `EXISTING` et 123 constats de dette `EXISTING` restent dans les rapports sources sans explication LLM (`LLM_EXPLAIN_EXISTING=false`) et ne sont pas inclus dans `correlated_findings` ; la limite « 108 constats préexistants omis de la vue détaillée » figure dans la synthèse. Contrôle hors ligne associé (`reports/real_pr/cubic1_offline`) : 12/0/0.

Contrôle de non-fuite : les valeurs sensibles présentes dans `.env` ont été recherchées dans
`docs/`, `reports/real/`, `reports/real_pr/` → aucune occurrence. Limites : échantillon de 6 PR,
règles Semgrep locales étendues à 13 motifs mais toujours partielles face aux packs complets
(l'absence d'alerte sécurité ne prouve pas l'absence de vulnérabilité ; faux positifs possibles sur
MD5/SHA-1 ou `yaml.load` avec loader sûr), 3 revues LLM seulement. Ces résultats justifient le
passage aux évaluations CodeReviewer et SWE-bench ; ils ne constituent pas un benchmark à eux seuls.

### 5.6 Pipeline automatique revue → datasets (smoke réel, 2026-12-25)

Smoke réel du runner `DatasetSuiteRunner` sur un job synthétique de type PR
(`smoke/shop#42`) avec la limite par défaut de 5 échantillons CodeReviewer, sans appel LLM et
sans relance du harness Docker. Le job factice ne sert qu'à fournir les chemins de sous-ensembles
et le préfixe des rapports ; les métriques restent celles des sous-ensembles locaux fixes et sont
indépendantes de la PR.

| Tâche | Durée | Rapport persisté | Résultat réel |
|---|---|---|---|
| MSG | 126,343 s | `codereviewer_msg_smoke_shop_42_deadbeef` | 5 échantillons, 5 commentaires de référence, 1 constat, 0 apparié, 1 rejeté motivé, 0 ambigu ; rappel adressable `None` (dénominateur nul) ; précision borne basse 0,0 |
| CLS (ablations) | 254,604 s | `codereviewer_cls_smoke_shop_42_deadbeef` | 5 échantillons ; exactitude 0,2, précision 0,0, rappel 0,0, F1 0,0, MCC −0,6667, exactitude équilibrée 0,1667, prévalence 0,4 ; ablations exécutées et persistées |
| REF déterministe | 1,576 s | `codereviewer_ref_smoke_shop_42_deadbeef` | 5 tentés, 0 valide, `no_change_rate=1.0`, `syntax_valid_rate=1.0`, tests fonctionnels indisponibles (`executed=0`, `available=false`) |
| Diagnostic SWE-bench | 293,226 s | `swebench_diag_smoke_shop_42_deadbeef` | 5 demandées / 5 évaluées / 0 échec / 0 défaillance de tous les agents ; reverse flag 0,0, fausses alarmes forward 0,2, Youden J −0,2, localisation reverse 0,0, patch file hit 0,0 |
| Statique + résolution | 10,449 s | `swebench_static_smoke_shop_42_deadbeef` | 5 chargées/préparées/soumises/référence patchée ; 4 patchs générés, 1 vide, 4 applicables proprement, 4 syntaxe valide, 2 dans le périmètre de référence, 0 test touché, 0 chemin non sûr, 4 comparables, 2 mêmes fichiers, 4 validés par le harness, **1 résolution confirmée**, 1 non évaluée par le harness ; génération 0,8, application 1,0, syntaxe 1,0, mêmes fichiers 0,5 |

Statut global `done`, erreur globale `null`, durée totale **686,41 s (~11 min 26 s)**, progression
55 → 95, les cinq tâches `done` et les cinq `results.json` valides (21 075 / 50 363 / 10 870 /
6 991 / 13 092 octets). Journaux `cls.log`, `msg.log`, `ref.log`, `swe_diagnosis.log`,
`swe_resolution.log` : 5 fichiers, 0 occurrence des valeurs sensibles du `.env`. Le client de test
Flask a rendu `/benchmarks` et les cinq pages de détail avec code 200 et valeurs attendues.

Le premier passage réel avait révélé un défaut MSG (`recall_addressable_references=None` formaté
avec `:.1%`) corrigé dans `src/datasets/code_reviewer/evaluate_msg.py` avec test de non-régression ;
le smoke ci-dessus est postérieur au correctif. Portée honnête : ce smoke valide le runner réel et
les cinq évaluations locales ; le chaînage Flask complet (revue puis étape datasets, verrou,
échec isolé, liens) est validé par les 12 tests `tests/ui/test_dataset_pipeline.py` avec un runner
de revue simulé, pas par une revue LLM réelle suivie du pipeline dans un même job (durée cumulée
estimée > 11 min).

## 6. CodeReviewer — résultats réels

Détail complet dans `docs/EVALUATION_CODEREVIEWER.md`. Sous-ensembles locaux de 30 échantillons tirés
en flux des archives de test (`--limit 30 --scan 300 --seed 0`), archives intactes ; un passage à
200 échantillons par tâche est rapporté en section 6.1.

| Tâche | Résultat réel principal | Limite |
|---|---|---|
| MSG | 30 échantillons ; 3 constats prédits, 0 apparié ; TP 0 / FP 3 / FN 30 ; rappel 0,000 ; précision borne basse 0,000 | similarité lexicale, vérité partielle, petit tirage |
| CLS | 30 évalués ; TP 6 / FP 3 / FN 9 / TN 12 ; exactitude 0,600 ; précision 0,667 ; rappel 0,400 ; F1 0,500 ; MCC 0,218 ; baseline toujours-alerter F1 0,667 | n = 30, IC larges, pas de LLM |
| REF déterministe | 30 tentatives, 30 `no_change`, 0 raffinement valide ; syntaxe finale 28/30 valide ; 0 exact | sans éditions fournies, `no_change` attendu |
| REF LLM borné | 3 tentatives, 1 `ok`, 1 `no_change`, 1 `invalid_edit` ; taux valide 0,333 ; syntaxe finale 3/3 ; 3 appels | modèle de repli, 3 échantillons, pas de test fonctionnel |

Réexécution après extension des règles de sécurité locales (2026-12-24) : MSG, CLS, REF déterministe
et REF LLM borné donnent les mêmes métriques que ci-dessus (détail dans
`docs/EVALUATION_CODEREVIEWER.md`, section 4.3). Aucun résultat CodeReviewer ne doit être lu comme un
score sur le dataset complet ni comme un taux de résolution de bugs.

### 6.1 Passage à 200 échantillons par tâche

Sous-ensembles `workspaces/eval/codereviewer_200/` (`--limit 200 --scan 2000 --seed 0`, archives
intactes), résultats du 2026-12-25 dans `reports/eval/codereviewer_{msg,cls,ref}_200/` :

| Tâche | Résultat réel principal | Limite |
|---|---|---|
| MSG (200) | 200 chargés/utilisables, 0 exclusion, 0 erreur d'agent, 10 approximatifs ; 73 constats (56 `size`, 17 `complexity`), 0 appariement ; TP 0 / FP 73 / FN 200 ; rappel 0,000 (IC95 [0,000 ; 0,000]) ; précision borne basse 0,000 | similarité lexicale, vérité partielle, sous-ensemble local |
| CLS (200) | 200 chargés et évalués, 0 exclusion, 0 erreur d'agent, 0 label manquant ; prévalence 0,520, taux d'alerte 0,180 ; TP 16 / FP 20 / FN 88 / TN 76 ; exactitude 0,460, précision 0,444, rappel 0,154, F1 0,229, MCC −0,071 ; IC95 bootstrap F1 [0,143 ; 0,314], MCC [−0,199 ; 0,075] ; baseline toujours-alerter F1 0,684 (IC95 [0,611 ; 0,742]) | n = 200, pas de LLM, sous-ensemble local, résultat inférieur à la baseline triviale |
| REF déterministe (200) | 200 tentatives, 200 `no_change`, 0 valide ; syntaxe finale 188/200 valide (0,940) ; 0 exact ; similarité moyenne de lignes 0,987 ; tests fonctionnels indisponibles | sans éditions fournies, `no_change` attendu ; pas de test fonctionnel |

Notes sur les rapports 200 : `codereviewer_msg_200` et `codereviewer_ref_200` ont été rafraîchis au
schéma courant (rejeu pour MSG, relance déterministe pour REF) ; `codereviewer_cls_200` reste à
l'ancien schéma (sans ablations/sous-groupes/définitions de classe positive). L'interface Flask
l'affiche partiellement sans recalculer les métriques.

## 7. SWE-bench — résultats réels et limites

Détail complet dans `docs/EVALUATION_SWEBENCH.md`.

- **Prérequis (2026-12-25)** : `python scripts/run_swebench_resolution.py --check-env --harness-python .venv-swebench/Scripts/python.exe` → code 0 ; Docker démon joignable, `swebench 5.0.2` présent dans `.venv-swebench`, 165 Go libres. Les essais antérieurs du 2026-12-24 (démon arrêté, paquet absent) sont caducs.
- **Sous-ensemble** : 5 instances réelles issues du Parquet de test (`pallets__flask-4169`,
  `psf__requests-1888`, `psf__requests-2466`, `psf__requests-2873`, `psf__requests-4718`).
  Le Parquet local ne contenant pas les champs `image`/`eval_script`/`eval_type`/`log_parser` requis
  par `swebench 5.x`, `scripts/prepare_swebench_harness_subset.py` a extrait les **mêmes** identifiants
  du dataset Hugging Face officiel `SWE-bench/SWE-bench` vers le JSON dérivé
  `workspaces/eval/swebench/harness_subset.json` ; archives originales intactes.
- **Diagnostic agents** (relancé avec `--security --semgrep-config config/semgrep/local_rules.yaml`, agents `technical_debt`, `dependency`, `security`) : 5 évaluées, 0 échec, 0 erreur agent (0 constat Sécurité actif sur ces correctifs historiques) ; `reverse_flag_rate` 0,000, `forward_false_alarm_rate` 0,200, `discrimination_youden_j` −0,200 ;
  `reverse_localization_rate` 0,000. Ces chiffres sont défavorables et rapportés tels quels.
- **Génération de patchs** : 5 tentatives, 4 `ok`, 1 `llm_error` (prompt estimé 12 411 > limite
  12 000 pour `psf__requests-2873`) ; 4 appels LLM, 4/5 patchs produits (modèle de repli borné
  `gemini-3.5-flash-lite`, `.env` inchangé).
- **Validation statique hors Docker** : 5 soumis, 4 générés, 4 appliqués proprement, 4 syntaxe valide
  (0 non vérifiée), 2 dans le périmètre des fichiers de référence, 2 mêmes fichiers que la référence,
  0 patch touchant les tests, 0 chemin non sûr ; taux de génération 0,800, application 1,000 parmi
  générés, syntaxe 1,000 parmi générés, mêmes fichiers 0,500 parmi générés.
- **Rapport combiné statique + officiel** (`reports/eval/swebench_static/results.json`, régénéré avec
  `--harness-report ...20261225.json`) : 12 états persistés (`validation.states`), compteurs 4
  générés / 1 vide / 4 applicables / 4 syntaxe valide / 4 exécutés / 1 passé / 3 échecs / 1
  `resolved_confirmed` / 4 `resolution_not_confirmed` / 0 `validation_unavailable` ; taux distincts
  tests passés parmi les jugés 1/4 = 0,250, résolution officielle parmi les soumis 1/5 = 0,200,
  dénominateurs persistés (5, 5, 4, 4). `meta.harness.status="evaluated"` ; chaque instance porte
  ses `validation_states` et `confirmed_resolution`. Aucun patch vide n'est exclu de la population.
- **Harness officiel (2026-12-25, Docker)** : `run_swebench_resolution.py --evaluate-only` via le
  wrapper Windows `src/datasets/swe_bench/_harness_entry.py` (LF pour `eval.sh`/`patch.diff`, UTF-8
  en lecture/écriture pour `test_output.txt`, `report.json`, `run_instance.log`) ;
  rapport `reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`.
  Résultat officiel : **5 soumis, 4 complétés/jugés, 1 résolu (`pallets__flask-4169`), 3 non résolus
  (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`), 1 patch vide
  (`psf__requests-2873`), 0 erreur, 0 échec infrastructure ; taux de résolution 1/5 = 0,200**.
  - `pallets__flask-4169` : `FAIL_TO_PASS` 1/1, `PASS_TO_PASS` 24/24 → **résolu**.
  - `psf__requests-1888` : `FAIL_TO_PASS` 7/7 mais 2 échecs `PASS_TO_PASS`
    (`test_POSTBIN_GET_POST_FILES_WITH_DATA`, `test_pyopenssl_redirect`) → non résolu.
  - `psf__requests-2466` : 2 échecs `FAIL_TO_PASS` (`test_auth_is_stripped_on_redirect_off_host`,
    `test_vendor_aliases`) et 3 échecs `PASS_TO_PASS` → non résolu.
  - `psf__requests-4718` : 4 échecs `FAIL_TO_PASS` (`test_should_strip_auth_*`), `PASS_TO_PASS` 121/121
    → non résolu.
  - `psf__requests-2873` : patch vide (échec de génération), non jugé, compté non résolu.
  Un gold-check réel sur `pallets__flask-4169` avait renvoyé 1/1 résolu après correction LF. Ce
  résultat valide l'installation du harness et mesure le générateur de patchs + LLM, **pas** les
  quatre agents de revue ; n = 5, aucun taux extrapolable.

## 8. Sécurité, secrets et intégrité des données

- `.env` est exclu par `.gitignore` (avec `__pycache__/`, `.venv/`, `.venv-swebench/`, `workspaces/`,
  `reports/eval/`, `logs/run_evaluation/`) et n'a été copié dans aucun dossier `docs/` ou `reports/`.
- Analyse des livrables (2026-12-25) : les 2 variables sensibles présentes dans `.env` ont été
  recherchées dans 233 fichiers `docs/` et `reports/` (5,25 Mo, y compris les rapports réels, le
  profil registre, les évaluations à 30 et 200 échantillons et le harness) sans aucune occurrence
  (aucune valeur affichée) ; scan élargi à `docs/`, `reports/`, `src/`, `tests/`, `scripts/`
  (hors `__pycache__`) : 444 fichiers, 0 occurrence.
- Les valeurs du `.env` n'ont jamais été imprimées ; les tests de rédaction (`test_redaction.py`,
  `test_app.py`, test sous-processus sécurité) couvrent logs, erreurs, HTML et `job.json`.
- Aucune archive originale CodeReviewer ou SWE-bench n'a été modifiée, déplacée ou supprimée ; aucun
  envoi d'archive complète à un LLM (seuls des extraits bornés sont utilisés).
- Aucune commande `git init`, aucun commit ni push n'a été exécuté (le dossier n'est pas un dépôt Git).
- Aucun conteneur, volume, image ou cache Docker n'a été supprimé ou nettoyé.

## 9. Ce qui n'a pas été validé (et pourquoi)

| Élément | Raison | Impact |
|---|---|---|
| Revue LLM avec `gemini-3.8-flash` (premier modèle configuré) | fournisseur indisponible (504/503) lors des essais | chemin LLM validé avec le modèle actuel `.env` (`gemini-3.5-flash-lite`), 19/0/0 |
| Harness SWE-bench | sous-ensemble de 5 instances seulement (4 jugées, 1 patch vide) | 1 résolution confirmée (`pallets__flask-4169`) ; résultat non extrapolable, mesure le générateur de patchs + LLM, pas les agents de revue |
| Passages à l'échelle CodeReviewer (dataset complet) | choix de sous-ensembles locaux (30 et 200 selon la tâche ; 3 pour REF LLM) | indicateurs seulement |
| Tests fonctionnels des raffinements REF | hors périmètre de l'évaluateur (statique) | `valid_refinement_rate` ≠ résolution de bug |
| Tests UI dans un vrai navigateur (visuel) | vérification par snapshot d'accessibilité du navigateur intégré sur `/benchmarks`, `/benchmarks/cls`, `/benchmarks/swebench/swebench_static` ; capture d'écran impossible (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`, surface masquée) | structure et contenu vérifiés par AX + tests Flask (47 tests UI) ; aucune validation visuelle par capture |
| Nettoyage/relance Docker | interdit par les consignes | environnement Docker laissé intact |
| Revue LLM réelle suivie du pipeline datasets dans un même job Flask | le smoke réel a validé les 5 tâches datasets (686,41 s) et les tests valident le chaînage Flask avec revue simulée ; une revue LLM réelle ajouterait plusieurs minutes | chaînage couvert par 12 tests ; smoke réel du runner et rendu Flask des rapports validés séparément (§5.6) |

## 10. Preuve de réalisation des compléments 19–24 (2026-12-25)

Chaque ligne renvoie à un artefact ou un test réellement exécuté. Les résultats sont locaux aux
sous-ensembles indiqués et ne sont pas extrapolables aux datasets complets.

| Composant | Preuve réelle | Résultat observé / statut |
|---|---|---|
| Chargement CLS réel | `reports/eval/codereviewer_cls/results.json` lu par `tests/ui/test_benchmarks.py` et Flask `/benchmarks/cls` | 30 échantillons, définitions de classe positive (`y=1`/`msg` non vide, 15 626/31 252), valeurs persistées affichées sans recalcul ; OK (local) |
| Métriques CLS vérifiées | `evaluate_cls.py` + tests §3 ; 30 et 200 échantillons | 30 : TP6/FP3/FN9/TN12, F1 0,500, MCC 0,218 ; par classe et support ; baseline toujours-positif F1 0,667 ; sous-groupes et bootstrap 300 (percentile, unité hunk, niveau 95 %, graine 0) ; OK (local) |
| Ablations CLS | `ablations.results` persisté (workflow relancé) | sans `technical_debt` : 0 TP, F1 `None` ; sans `security` : TP6/FP3/FN9/TN12, F1 0,500 ; 0 appel LLM ; OK (local) |
| Chargement MSG réel | `reports/eval/codereviewer_msg{,_200}/results.json` (rejeu `--from-results`) + Flask | 30 : 3 associations rejetées motivées ; 200 : 73 rejetées motivées ; 0 appariée, 0 ambiguë ; OK (local) |
| Matching MSG vérifié | `evaluate_msg.py` + tests dédiés + `matching_diagnostics` persisté | critères séparés, seuils déclarés avant évaluation, un-pour-un glouton, enregistrements par association, par agent ; 1/16 réf. adressables ; OK (local) |
| Chargement REF réel | `reports/eval/codereviewer_ref{,_200}/results.json` + Flask `/benchmarks/ref` | dimensions séparées, syntaxe 28/30 et 188/200, exact 0, similarité 0,986/0,987, tests fonctionnels indisponibles ; OK (local) |
| Moteur `CodeRefinementEngine` validé | `tests/datasets/test_refinement_engine.py` (chemins, motif unique, copie, syntaxe, LLM borné, isolation) | tests passés dans la suite complète ; `reference_target_passed_to_engine=false` ; OK |
| Adaptateur SWE-bench réel | `reports/eval/swebench_diagnosis/results.json`, `swebench_resolution/results.json`, `predictions.jsonl` | 5 instances réelles, 4 patchs générés, 1 `llm_error` (prompt 12 411 > 12 000) ; 0 erreur agent diagnostic ; OK (local) |
| Diagnostic traçable | `reports/eval/swebench_diagnosis/results.json` + Flask `/benchmarks/swebench/swebench_diagnosis` | 5 instances, reverse 0,0, forward 0,2, J −0,2 ; aucune alerte Sécurité active ; OK (local) |
| Séparation génération/évaluation | `spaces.py`, `ref_isolation.py`, tests anti-fuite | aucun champ référence dans l'espace génération/prompt ; tests dédiés passés ; OK |
| Workspace vérifié | `workspace.py` + `tests/datasets/test_swebench_spaces_states.py` | commit exact, nettoyage des worktrees, erreurs clone/commit typées ; OK |
| PatchGenerator | `patch_generator.py` + `predictions.jsonl` + tests | interface indépendante, fichiers autorisés, diff, vérification non-vacuité/applicabilité ; 4 patchs produits ; OK (local) |
| Harness officiel | rapport `agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json` + `swebench_static` combiné | 5 soumis, 4 jugés, 1 confirmé (`pallets__flask-4169`), 3 échecs, 1 vide, 0 erreur ; `validation_unavailable=0` ; OK (local) |
| Persistance et récupération | `reports/eval/*/results.json` relus par Flask et tests UI | rapports valides, partiels, vides, absents et corrompus gérés ; aucun recalcul ; OK |
| Pipeline automatique post-revue | `tests/ui/test_dataset_pipeline.py` (12 tests) + smoke réel runner 5 échantillons (§5.6) + rendu Flask des 5 rapports | cinq tâches `done` en 686,41 s, 5 rapports valides, journaux sans secret ; chaînage Flask et échec isolé couverts par tests ; OK (local, portée §5.6) |
| Pages Flask et données | `tests/ui/test_benchmarks.py` (12 tests, 47 tests UI au total) + navigateur intégré AX | `/benchmarks`, `/benchmarks/agents`, `/benchmarks/history`, tâches, rapports, instances ; valeurs persistées vérifiées ; OK (structurel, sans capture) |
| Tests et contrôles | `pytest -q`, `ruff check .`, `compileall`, imports, scan secrets | `503 passed in 557.57s (0:09:17)` ; Ruff `All checks passed!` ; compilation/imports OK ; 444 fichiers scannés, 0 secret ; OK |

### 10.1 Limites et éléments non validés (signalés explicitement)

- **REF** : aucun test fonctionnel exécuté ; `functional_tests.available=false`, `executed=0`,
  `success_rate=null`. Syntaxe et similarité à la référence ne sont pas des corrections.
- **SWE-bench** : échantillon de 5 instances seulement ; 1 résolution confirmée n'est pas un score
  extrapolable ; le patch vide est compté dans la population et non exclu ; la génération mesure le
  générateur de patchs + LLM, pas les quatre agents de revue.
- **Rapports d'ancien schéma** : `codereviewer_cls_200` (pas d'ablations/sous-groupes/définitions de
  classe positive) et `codereviewer_ref_llm` (3 échantillons) sont affichés partiellement, sans recalcul.
- **Taille et puissance** : 30/200 échantillons locaux ; IC bootstrap larges ; sous-groupes
  langage/projet insuffisants ; aucune différence déclarée significative. MSG utilise une similarité
  lexicale par défaut ; CLS/MSG n'utilisent aucun LLM (comparaison à des méthodes génératives non
  directe) ; REF LLM et génération SWE-bench concernent un modèle de repli borné.
- **Interface Flask** : validation visuelle par capture non réalisée (surface masquée) ; seule la
  structure/contenu AX et les tests Flask sont vérifiés. Serveur de développement local sans
  authentification, à ne pas exposer.
- **Aucun score global mixte** n'est construit dans `/benchmarks` ; chaque tâche garde ses métriques,
  dénominateurs, exclusions et définitions.
- **Pipeline automatique** : smoke réel du runner sur 5 échantillons (686,41 s, cinq tâches `done`) ;
  le chaînage Flask complet est couvert par tests avec revue simulée, pas encore par une revue LLM
  réelle suivie du pipeline ; les métriques portent sur les sous-ensembles fixes et ne décrivent pas
  la PR soumise ; le harness Docker n'est pas relancé (seul un rapport persistant est combiné).

Aucune valeur sensible n'a été affichée lors de ces contrôles ; `.env` reste exclu et intact.
