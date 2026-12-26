# Améliorations apportées

Pour chaque modification : problème, correctif, fichiers, impact, tests. Les chiffres de tests sont
ceux de `docs/VALIDATION_REPORT.md` (commandes réellement exécutées).

## 1. Appariement BASE/HEAD stable (`src/core/matching.py`)
- **Problème** : les clés de comparaison contenaient le numéro de ligne (dette) ou ignoraient les
  occurrences multiples (sécurité) → faux NEW/FIXED et faux négatifs.
- **Correctif** : champ optionnel `Finding.fingerprint` (« groupe@@détail ») ; appariement un pour
  un : (1) empreinte exacte, (2) même groupe dans l'ordre des lignes → « modifié », (3) reste → NEW/FIXED.
  Les constats sans empreinte (autres analyseurs) reçoivent une empreinte dérivée de leurs champs.
- **Fichiers** : `src/core/matching.py` (nouveau), `src/core/schemas.py`.
- **Tests** : `tests/analyzers/test_quality_stability.py`, `test_security_regression_detection.py`.

## 2. Dette technique
- `metrics.py` : noms qualifiés (`Classe.méthode`), fonctions anonymes nommées d'après leur variable
  (`const load = () => …`), noms C/C++ corrects ; opérateurs logiques lus sur le nœud (plus de
  recherche de texte dans une chaîne) ; nœuds de décision par langage (Java, C#, C/C++, Go, Rust,
  PHP, Ruby, JS/TS) ; seuls les nœuds nommés sont comptés.
- `analysis.py` : empreintes (fonction : chemin + nom ; duplication : fichier + fichiers liés +
  condensé du contenu) et identifiants uniques même pour des noms identiques.
- `comparison.py` : **MODIFIED = mesure en hausse** ; mesure en baisse → EXISTING avec mention
  « amélioration partielle ».
- **Impact** : les identifiants de constats changent par rapport aux anciens rapports.

## 3. Sécurité
- Une seconde occurrence d'une même règle dans un fichier est désormais NEW.
- Secret exposé avec confiance Semgrep HIGH → **CRITICAL** (`escalate_secrets_to_critical`, activé
  par défaut) : sans cela la règle de décision « alerte critique » ne pouvait jamais se déclencher.
- Alertes dupliquées dédoublonnées ; troncature à `max_findings` signalée dans `analysis_errors`.
- `semgrep_configs` : règles locales (hors ligne) ; `config/semgrep/local_rules.yaml` étendu à
  **13 règles** (injection de commande, `eval`/`exec`, injection SQL par formatage, désérialisation
  pickle/dill/marshal, chargement YAML non sûr, hachage faible MD5/SHA-1, TLS non vérifié, clés AWS
  et clés privées codées en dur). Les packs du registre (`p/security-audit`, `p/secrets`, ...) restent
  activables explicitement via `SEMGREP_CONFIGS` ou `--semgrep-config`.
- Semgrep : vérification de version réseau désactivée (195 s → 3 s par analyse hors ligne) ;
  exécutable retrouvé dans le venv même non activé.

## 4. Agents (LLM)
- **Dette et Sécurité** : les constats `EXISTING` ne sont plus envoyés au LLM par défaut
  (`explain_existing=False`, `LLM_EXPLAIN_EXISTING`) ; le résumé le mentionne.
- **Sécurité** : recommandation Semgrep conservée (celle du LLM passe dans l'explication) ;
  `max_tokens` aligné sur la limite du LLM ; lots limités à 12 constats.
- **Dépendances** : avertissement quand des constats ne sont pas transmis au LLM.
- Prompts, schémas de sortie et validations des réponses : inchangés.

## 5. Synthétiseur (`src/agents/synthesizer_agent/facts.py`, `agent.py`)
- Faits calculés en code : décomptes, couverture (completed/partial) et ses causes, constats bloquants.
- Prompt compacté et borné (60 000 caractères) ; champ `finding_ids` pour relier la synthèse aux sources.
- **Recalage** : gravité/statut repris des sources, constats NEW/MODIFIED ≥ medium omis par le LLM
  ajoutés, couverture recalée, **décision et risque jamais inférieurs aux planchers** (critique →
  `changes_required` ; grave ou analyse incomplète → `human_review_required`), compteurs recalculés.
- Relance corrective (appel conditionnel) puis **synthèse de repli déterministe** si le LLM échoue
  (`fallback_on_failure`, activé par le workflow ; désactivé par défaut pour garder le comportement historique).

## 6. Workflow (`src/orchestration/workflow.py`)
Mêmes nœuds, même ordre, plus : règles de couches chargées ; base alignée sur les renommages
(dette/sécurité, pas dépendances, où une rupture doit rester visible) ; fichiers trop gros/binaires/
illisibles transmis ; sauvegarde de chaque rapport dès sa production ; dégradation par agent si le LLM
échoue (`DEGRADE_ON_LLM_FAILURE`) ; `LLM_THINKING_LEVEL` configurable.

## 7. Évaluation (nouveaux modules, indépendants du workflow)
`src/evaluation/` (taxonomie, similarité, appariement, métriques, rapports), `src/datasets/code_reviewer/`,
`src/datasets/swe_bench/`, scripts dans `scripts/`. Voir `docs/EVALUATION_*.md`.

## 8. Hygiène
Accents restaurés, BOM/CRLF normalisés, fichiers `.bak`/`.backup` et un ancien `github_service_before_complete.py`
non référencé retirés de la copie livrée ; `.env` non inclus (utiliser `.env.example`).

## 9. Sécurité, anonymisation et robustesse du workflow
- **Masquage central** (`src/core/redaction.py`) : `mask_secrets` masque jetons GitHub/Gemini, clés AWS, clés privées PEM, en-têtes d'autorisation, affectations sensibles et chaînes à forte entropie ; `mask_finding_payload` assainit les constats persistés ; `RedactingFilter` s'installe sur les handlers de logs et masque aussi les traces d'exception. Utilisé aussi comme filtre au lancement des scripts et par l'interface Flask pour les erreurs de jobs.
- **Workflow** : les erreurs d'agents sont journalisées avec leur type et un message masqué/tronqué ; la statut d'agent (`_agent_status`) est dérivé des dégradations sans modifier les constats ; l'isolation par agent et la réservation de budget restent déterministes (voir sections 4–6).
- **Sécurité des sous-processus Semgrep** : liste blanche d'environnement pour ne pas transmettre `GOOGLE_API_KEY`/`GITHUB_TOKEN` ; tests dédiés.

## 10. Évaluateurs CodeReviewer indépendants (MSG, CLS, REF)
- **Séparation des modules** : `evaluate_msg.py` (réutilise l'appariement et les métriques de `evaluate.py`, recalcule les correspondances **par agent sur ses propres constats**), `evaluate_cls.py` (matrice de confusion, exactitude, précision, rappel, F1, MCC, prévalence, taux d'alerte, baseline toujours-alerter, IC bootstrap, exclusion des échantillons en erreur d'agent), `evaluate_ref.py` (tentés, taux de raffinement valide, no_change, syntaxe, taux d'erreurs LLM/budget/parsing, comparaison indicative au correctif de référence).
- **`CodeRefinementEngine`** (`refinement.py`) : mode déterministe par éditions exactes et mode LLM borné (`BaseLLM`, contrôle de taille de prompt avant appel, marqueurs de données non fiables contre les injections) ; validation des chemins, motif unique, application sur copie, syntaxe Tree-sitter, refus des éditions invalides, diff unifié, conservation du code original ; statuts `ok`, `no_change`, `parse_error`, `invalid_edit`, `syntax_error`, `llm_error`, `budget_exhausted`.
- **Scripts** : `run_codereviewer_msg_eval.py`, `run_codereviewer_cls_eval.py`, `run_codereviewer_ref_eval.py` ; `run_codereviewer_eval.py` conservé comme façade. `prepare_codereviewer_subsets.py` lit en flux les ZIP brutes sans extraction ni modification.
- **Tests** : `tests/datasets/test_codereviewer_evaluators.py`, `test_refinement_engine.py`, extension de `test_module_independence.py` (23 + 26 tests ciblés).

## 11. Interface Flask locale
- `src/ui/app.py` (`create_app(settings=None, runner=None)`) : validation locale URL GitHub (`GitHubService.parse_pr_url`), workspace, budget ; pages liste/détail/rapport ; téléchargement limité aux quatre rapports connus avec contrôle de chemin sous le dossier du job et sous `reports_dir` ; échappement Jinja ; gestion 400/404/409/413 ; en-têtes CSP et sécurité.
- `src/ui/jobs.py` : jobs en arrière-plan (thread daemon), persistance atomique `reports/{slug}/job.json`, verrou, reprise d'un job interrompu en `status="error"` avec `interrupted=True` (pas de reprise automatique silencieuse), masquage des erreurs, refus des conflits de PR active.
- Templates/static et lanceur `scripts/run_ui.py` ; 23 tests dans `tests/ui/test_app.py`.

## 12. SWE-bench local, voie sans Docker et harness officiel
- `loader.py` lit les Parquet en flux (`pyarrow`, batchs de 64) ainsi que JSON/JSONL ; `select_swebench_subset.py` sélectionne un sous-ensemble reproductible dans le vrai jeu de test local (5 instances `flask`/`requests`, 1 fichier, ≤ 30 lignes).
- Correction `RepoCache` (`workspace.py`) : racine résolue en absolu pour éviter les clones imbriqués quand un chemin relatif est utilisé.
- `offline_eval.py` + `run_swebench_static_eval.py` : application réelle des patchs dans un worktree, contrôle des chemins, refus des tests, syntaxe Python via Tree-sitter, comparaison indicative au correctif de référence ; **aucune exécution de tests** et statut `not_evaluated`/`confirmed_resolutions = 0` explicite.
- Résultats réels (sous-ensemble de 5) : diagnostic 5 évaluées/0 échec (rappel reverse 0.0, fausses alarmes forward 0.2, J −0.2) ; génération 4 patchs/5 (1 `llm_error` de taille de prompt), 4 appliqués proprement, 4 syntaxiquement valides, 2 sur les mêmes fichiers que la référence ; harness officiel exécuté le 2026-12-25 : 5 soumis, 4 jugés, **1 résolu** (`pallets__flask-4169`), 3 non résolus, 1 patch vide, 0 erreur. Voir `docs/EVALUATION_SWEBENCH.md`.

## 13. Qualité et tests
- Nettoyage Ruff (lignes trop longues, imports, enums `StrEnum`) sur l'ensemble du dépôt sans changer la logique des agents.
- Détection Semgrep des tests d'intégration corrigée (`semgrep_available()`, gère `semgrep.exe` sous Windows) : les tests réels ne sont plus ignorés à tort.
- `check_review_report.py` : sortie UTF-8 robuste sous Windows ; contrôle hors-ligne C02/C03 aligné sur le comportement réel de l'agent Dépendances (aucun appel LLM sans constat → couverture `completed`).
- Manifests : `Flask>=3.0`, `requests>=2.31`, `pyarrow>=15` (extra évaluation) ; README et docs réécrits avec les commandes vérifiées.

## 14. Règles de sécurité locales étendues et validation sur PR réelle
- **Règles** (`config/semgrep/local_rules.yaml`, 13 règles) : les 3 motifs initiaux (`shell=True`,
  `eval()`, clé AWS) sont complétés par `os.system`, `exec()`, SQL construit par `%`/`.format`/`+`/
  f-string, `pickle`/`dill`/`marshal` en désérialisation, `yaml.load` non sûr, MD5/SHA-1,
  `verify=False`, contexte SSL non vérifié et clé privée codée en dur. Les catégories
  `deserialization`, `cryptography` et `insecure_configuration` sont reconnues par l'analyseur et
  l'évaluation.
- **Tests** : `scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict`
  détecte les 12 extraits vulnérables et laisse `clean.py` propre ; test Semgrep réel étendu dans
  `tests/analyzers/test_security_real_semgrep.py` (catégories, secret CRITICAL, faux positifs).
- **Validation réelle** : PR publique `algodelinux/Cubic#1` (remplacement d'`os.system` par
  `subprocess.Popen` et de `pickle` par JSON) revue en mode hors ligne puis LLM borné (3 appels) :
  7 constats Sécurité `FIXED` (6 `os.system`, 1 `pickle.loads`) et 3 `EXISTING` MD5 détectés,
  `changes_required`/`high`, 25 contrôles réussis / 0 échec.
- **Profil registre** : packs seuls (`p/security-audit`, `p/secrets`, `p/python`) 8/12 extraits détectés
  (échec `--strict` code 2) ; profil combiné règles locales + packs 12/12 et code 0, avec alertes
  dupliquées sur les motifs communs. Revue hors ligne de `Cubic#1` avec ce profil
  (`reports/real_pr/cubic1_offline_registry`, check 12/0/0) : 15 constats Sécurité (9 FIXED,
  6 EXISTING MD5 dupliqués), dont `pickle.dumps` à `constructor.py:1567` en plus. Détail dans
  `docs/VALIDATION_REPORT.md`.
- **Limites** : ces règles locales restent un socle heuristique hors ligne, pas les packs complets
  Semgrep ; l'absence d'alerte ne prouve pas l'absence de vulnérabilité et les motifs peuvent
  produire des faux positifs (MD5/SHA-1 selon l'usage, `yaml.load` avec loader sûr).

## 15. Intégration réelle du harness SWE-bench et montée en échelle CodeReviewer
- **Environnement isolé** : `swebench==5.0.2` installé dans `.venv-swebench/` (hors `.venv/`), ajouté au `.gitignore` avec `logs/run_evaluation/`.
- **Sous-ensemble au schéma complet** : `scripts/prepare_swebench_harness_subset.py` lit en flux le dataset Hugging Face officiel `SWE-bench/SWE-bench` pour les mêmes identifiants que `subset.json` (le Parquet local n'a pas `image`/`eval_script`/`eval_type`/`log_parser`), écrit `workspaces/eval/swebench/harness_subset.json` ; archives originales intactes.
- **Compatibilité Windows** : `src/datasets/swe_bench/_harness_entry.py` force LF pour `eval.sh`/`patch.diff` et UTF-8 en lecture/écriture pour `test_output.txt`, `report.json`, `run_instance.log` ; `harness.py` l'utilise sous Windows. Aucune modification du paquet officiel (restauré intact) ; test de non-régression dédié.
- **Résultat officiel** : `pallets__flask-4169` résolu (`FAIL_TO_PASS` 1/1, `PASS_TO_PASS` 24/24) ; `psf__requests-1888` (7/7 cibles mais 2 échecs existants), `psf__requests-2466` (2 échecs cibles, 3 échecs existants), `psf__requests-4718` (0/4 cibles) non résolus ; `psf__requests-2873` patch vide ; 0 erreur, 0 échec infra.
- **CodeReviewer à 200 échantillons** (préparation `--limit 200 --scan 2000 --seed 0 --output-dir workspaces/eval/codereviewer_200`, archives intactes) : MSG 200 chargés, 0 exclusion/erreur agent, 73 constats (56 `size`, 17 `complexity`), 0 appariement (TP=0, FP=73, FN=200, rappel 0,000) ; CLS 200 évalués, 0 exclusion/erreur agent, prévalence 0,520, TP=16, FP=20, FN=88, TN=76, exactitude 0,460, précision 0,444, rappel 0,154, F1 0,229, MCC −0,071, baseline toujours-alerter F1 0,684 ; REF déterministe 200 `no_change`, syntaxe 188/200 valide (0,940), 0 exact, similarité moyenne 0,987. Résultats réels dans `reports/eval/codereviewer_{msg,cls,ref}_200/` et détaillés dans `docs/EVALUATION_CODEREVIEWER.md` ; toujours des sous-ensembles locaux, pas le dataset complet.

## 16. Compléments 19–24 : évaluations approfondies, séparation SWE-bench et tableau de bord Flask
- **CLS** : classe positive définie sur le label réel (`y=1` / commentaire humain non vide), conversion constat actif ≥ `MEDIUM`, exclusions explicites, métriques par classe/support, baselines, sous-groupes, ablations individuelles réellement exécutées (workflow relancé sans `technical_debt` ou sans `security`, 0 appel LLM), bootstrap documenté.
- **MSG** : matching configurable avec critères examinés séparément, seuils déclarés avant évaluation, décisions par association (preuves, critères satisfaits/non satisfaits, justification), statistiques globales et par agent distinguant adressables/non adressables, faux positifs/négatifs, ambiguës et non évaluables ; rejeu `--from-results` sans appel LLM.
- **REF** : `ref_isolation.py` sépare la vue de génération de la référence ; copie de travail, préservation de l'original, refus des chemins hors workspace et éditions ambiguës ; dimensions syntaxe / similarité / tests fonctionnels séparées, ces derniers explicitement indisponibles (`available=false`).
- **SWE-bench** : `spaces.py` (isolation génération/évaluation), `workspace.py` (commit vérifié, nettoyage), `PatchGenerator` indépendant avec vérification, `states.py` (12 états et taux à dénominateurs distincts), rapport statique combiné au harness officiel (1 résolution confirmée sur 5, 4 jugées, 1 patch vide).
- **Flask** : `src/ui/benchmarks.py` et six templates (`_charts`, `benchmark_synthesis`, `benchmark_task`, `benchmark_agents`, `benchmark_history`, `benchmark_instance`) ; lecture seule des rapports persistés autorisés, sans recalcul, états partiel/vide/erreur, synthèse sans score global mixte, pages détail par instance.
- **Tests** : `tests/datasets/test_swebench_spaces_states.py`, `tests/datasets/test_codereviewer_evaluators.py`, `tests/datasets/test_refinement_engine.py`, `tests/ui/test_benchmarks.py` (12 tests) ; 35 tests UI pour les compléments 19–24, 47 avec `tests/ui/test_dataset_pipeline.py` (12 tests, section 17).

## 17. Enchaînement automatique agents → datasets après chaque revue
- **Pipeline** (`src/pipeline/dataset_suite.py`, `src/pipeline/__init__.py`) : après une revue réussie, si la case `run_datasets` est cochée (par défaut dans le formulaire), exécute séquentiellement via les scripts CLI existants en sous-processus : MSG, CLS avec ablations, REF déterministe, diagnostic SWE-bench (Sécurité et règles locales), validation statique SWE-bench combinée au dernier rapport harness officiel persistant. Aucun nouvel appel LLM, aucun harness Docker relancé, aucun import des modules d'évaluation par le pipeline.
- **Intégration Flask** (`src/ui/app.py`, `src/ui/jobs.py`, `templates/index.html`, `job.html`) : champs persistés `run_datasets`, `dataset_status`, `dataset_tasks`, `dataset_error`, `pipeline_stage` ; statut global `done/partial/error/unavailable/skipped/disabled` ; la revue reste `running` pendant l'étape datasets puis `done`, et un échec dataset ne supprime pas les rapports de revue.
- **Persistance et isolation** : un rapport par job et par tâche (`reports/eval/{codereviewer_msg,codereviewer_cls,codereviewer_ref,swebench_diag,swebench_static}_<slug>_<token>/`) sans écrasement ; journaux masqués `reports/<slug>/eval_logs/<tâche>.log` ; verrou partagé entre jobs pour sérialiser les suites de plusieurs PR ; timeout par tâche configurable.
- **Métriques** : portent sur les sous-ensembles locaux de référence et sont **indépendantes de la PR soumise** ; les liens « Consulter » ouvrent les pages `/benchmarks/<tâche>/<report_id>` en lecture seule.
- **Correctif réel MSG** : `recall_addressable_references=None` (dénominateur nul) ne fait plus échouer le rapport en langage clair ; affichage `indisponible (dénominateur nul)` et test de non-régression.
- **Réglage** : `DATASET_PIPELINE_LIMIT=5` par défaut (30 = sous-ensembles validés, plus long avec Semgrep) ; `DATASET_PIPELINE_TIMEOUT_SECONDS=600` par tâche ; détails dans README et `.env.example`.
- **Smoke réel** : les cinq tâches ont terminé `done` en **686,41 s (~11 min 26 s)** sur 5 échantillons (MSG 126,3 s, CLS 254,6 s, REF 1,6 s, diagnostic SWE 293,2 s, statique 10,4 s) ; 5 rapports valides, 1 résolution confirmée, journaux sans secret, 5 pages `/benchmarks` rendues en 200. Portée : runner + rendu ; chaînage Flask validé par tests avec revue simulée, pas encore par une revue LLM réelle suivie du pipeline.
- **Tests** : `tests/ui/test_dataset_pipeline.py` (12 tests, dont sérialisation concurrente et intégration Flask), extension de `tests/test_module_independence.py` et `tests/datasets/test_codereviewer_evaluators.py`.

## Limitations connues et travaux restants
- **SWE-bench** : harness officiel exécuté sur 5 instances seulement (4 jugées, 1 patch vide) : 1 résolution confirmée (`pallets__flask-4169`), 3 non résolues ; ce n'est pas un classement SWE-bench et cela mesure le générateur de patchs + LLM, pas les quatre agents de revue. Le modèle configuré `gemini-3.8-flash` a échoué (504/503) ; les essais réels ont utilisé `gemini-3.5-flash-lite` via surcharge de commande, sans modifier `.env`.
- **CodeReviewer** : sous-ensembles locaux (30 et 200 pour MSG/CLS et REF déterministe, 3 pour REF LLM) ; la similarité MSG est lexicale (pas de validation sémantique) ; l'agent Dépendances n'est pas évaluable sur un seul fichier ; la reconstruction sans `oldf` est approximative. Les taux ne représentent pas le dataset complet.
- **REF** : mode déterministe sans éditions structurées = `no_change` par conception ; `valid_refinement_rate` n'est pas un taux de résolution de bugs ; aucun test fonctionnel n'est exécuté.
- **Interface Flask** : serveur de développement local uniquement, pas d'authentification/multi-utilisateurs ni de file de tâches distribuée ; pas de reprise automatique après arrêt brutal. Le pipeline automatique exécute les évaluations en série (une PR à la fois) et peut prendre plusieurs minutes avec Semgrep (686,41 s mesurés pour 5 échantillons) ; il ne relance ni génération de patchs SWE-bench ni harness Docker.
- Le calcul de complexité ne couvre pas les langages hors Python/JS/TS/Java/C/C++/C#/Go/Rust/PHP/Ruby ; `.vue`, `.kt`, etc. restent signalés comme non analysés.
- Le Synthétiseur reste rédigé par le LLM : le recalage garantit les faits, pas la qualité du texte.
- `severity_rules.yaml` et `analyzers.yaml` sont des documents de référence non consommés par le code.
- Aucun `git init`, commit ou push n'a été effectué ; `.env` reste exclu de `.gitignore` et ne doit jamais être livré.

## Fichiers créés
`src/core/matching.py`, `src/services/file_alignment.py`, `src/agents/synthesizer_agent/facts.py`,
`src/evaluation/*`, `src/datasets/code_reviewer/*`, `src/datasets/swe_bench/*`,
`config/semgrep/local_rules.yaml`, `scripts/{_bootstrap,run_codereviewer_eval,select_swebench_subset,prepare_swebench_harness_subset,run_swebench_diagnosis,run_swebench_resolution}.py`,
`src/datasets/code_reviewer/ref_isolation.py`, `src/datasets/swe_bench/{spaces,states}.py`, `src/ui/benchmarks.py`,
`src/ui/templates/{_charts,benchmark_synthesis,benchmark_task,benchmark_agents,benchmark_history,benchmark_instance}.html`,
`src/pipeline/__init__.py`, `src/pipeline/dataset_suite.py`, `tests/ui/test_dataset_pipeline.py`,
`tests/…` (voir rapport de validation), `.env.example`, `.gitignore`, `docs/*`.

## Fichiers modifiés
`src/core/schemas.py`, `src/analyzers/quality/{metrics,duplication,analysis,comparison,models}.py`,
`src/analyzers/security/{models,analysis,comparison,semgrep_runner}.py`,
`src/agents/{technical_debt,security,dependency,synthesizer}_agent/agent.py`,
`src/agents/synthesizer_agent/{prompts,schemas}.py`, `src/orchestration/{state,workflow}.py`,
`src/services/llm_service.py`, `config/settings.py`, `pyproject.toml`, `README.md`, encodage de nombreux fichiers.
Enchaînement automatique : `src/ui/app.py`, `src/ui/jobs.py`, `src/ui/templates/{index,job}.html`,
`src/ui/static/style.css`, `src/datasets/code_reviewer/evaluate_msg.py`, `.env.example`,
`tests/ui/test_dataset_pipeline.py`, `tests/datasets/test_codereviewer_evaluators.py`,
`tests/test_module_independence.py`.

## Fichiers volontairement inchangés
`src/services/github_service.py`, prompts des agents Dépendances/Dette/Sécurité, `src/analyzers/dependency/*`,
`src/language_engine/*`, schémas `DependencyAnalysisResult`/`SecurityAnalysisResult`.
