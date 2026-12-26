# Recette complète de bout en bout

Chaque ligne indique la fonctionnalité, le scénario ou la commande, le résultat attendu, le résultat
réellement observé et le statut. Les preuves détaillées (sorties, codes de retour, limites) sont dans
`docs/VALIDATION_REPORT.md` et `docs/EVALUATION_*.md`.

Statuts : **OK** = vérifié par exécution réelle ; **OK (local)** = vérifié sur sous-ensemble local, non
extrapolable au dataset complet ; **Non validé** = bloqué par une dépendance externe indisponible ;
**Non exécuté** = hors périmètre ou dépend d'une action utilisateur.

## 1. Revue multi-agents et CLI

| # | Fonctionnalité | Scénario / commande | Attendu | Résultat réel | Statut |
|---|---|---|---|---|---|
| R1 | Cycle de dépendances | test intégration PR démo D + `pytest tests/integration/test_demo_pr_expected_results.py` | NEW `circular_dependency` | test exécuté avec vrai Semgrep, attendu vérifié | OK |
| R2 | Import cassé / règles de couches | tests unitaires dédiés | NEW `broken_dependency` | tests passés | OK |
| R3 | Complexité / taille / duplication | tests dédiés + PR démo A | constats NEW attendus | `classify` NEW complexity ; tests passés | OK |
| R4 | Stabilité des lignes (pas de faux NEW/FIXED) | tests `test_quality_stability.py` + PR B | EXISTING `legacy_discount` | passés | OK |
| R5 | Sécurité : nouvelles failles | PR démo A + tests réels Semgrep | 2 NEW (shell, eval) | détectés | OK |
| R6 | Sécurité : préexistante / corrigée | PR C / PR E | EXISTING / FIXED | tests passés | OK |
| R7 | Secret exposé et vulnérabilités locales | `scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict` | CRITICAL secrets, 13 règles locales | 12/12 extraits vulnérables détectés (dont AWS et clé privée CRITICAL), `clean.py` propre, code 0 | OK |
| R8 | Renommage de fichier | tests dédiés + PR C | pas de faux NEW/FIXED | passés | OK |
| R9 | Langage non analysé / gros fichier | tests dédiés | limitation explicite, jamais « exempt » | passés | OK |
| R10 | Budget nul / agents non financés | tests budget + mode `--no-llm` | aucune exception globale, rapports cohérents | 4 rapports produits sur PR réelle `cmolloja01/python_scripts#1`, check 11/0/0 | OK |
| R11 | Panne LLM simulée | tests résilience / dégradation | `degraded_agents`, constats conservés | passés | OK |
| R12 | Mode sans LLM CLI réel | `python -m scripts.run_full_review --pr https://github.com/cmolloja01/python_scripts/pull/1 --no-llm --output reports/real/final_no_llm` | 4 rapports, aucun appel LLM (`llm_calls=0`) | sortie 0, 4 rapports + review index, `llm_calls=0`, décision `human_review_required`, dégradés `technical_debt`,`security`, dépendances sans constat `completed` | OK |
| R13 | Contrôle des rapports sans LLM | `python scripts/check_review_report.py --dir reports/real/final_no_llm --mode offline` | aucun échec | 11 réussis, 0 avertissement, 0 échec (sortie 0) | OK |
| R14 | Revue LLM complète (premier modèle configuré) | modèle `gemini-3.8-flash` du `.env` initial | explications + synthèse | **échec fournisseur** : 504 `DEADLINE_EXCEEDED` (30 s) puis 503 `UNAVAILABLE` ; aucun résultat inventé | Non validé (modèle indisponible) |
| R15 | Revue LLM complète (modèle actuel `.env`) | `python -m scripts.run_full_review --pr .../pull/1 --max-llm-calls 6 --output reports/real/test_llm_configured` | résumés, budget, synthèse | 3 appels LLM / plafond 6, 0 agent dégradé, `test_llm_bounded` et `test_llm_configured` check **19/0/0** ; 1 préexistant expliqué par la synthèse, aucun NEW | OK |
| R16 | Sécurité des logs et erreurs | `pytest tests/core/test_redaction.py tests/analyzers/test_security_subprocess_env.py tests/ui/test_app.py` | aucun secret dans logs/erreurs/HTML | tests passés | OK |
| R17 | Scénario PR F complet (hors ligne simulé) | `pytest tests/integration/test_demo_pr_expected_results.py tests/integration/test_review_acceptance.py` | 3 agents, statuts NEW/FIXED/EXISTING | 13 tests ciblés passés ; PR F générée pour validation LLM réelle (`docs/PROTOCOLE_TEST_PR.md`) | OK (local) |
| R18 | PR GitHub réelles hors ligne (5 PR) | `run_full_review --no-llm --output reports/real_pr/<pr>` + `check_review_report --mode offline` | constats réels, contrôle sans échec | Void#15 12/0/0 ; warden#1 12/0/0 ; audit-mcp#2 11/0/0 ; pinky#6 12/0/0 ; Renaissance#141 11/0/0 | OK (local) |
| R19 | PR GitHub réelle LLM (dette + sécurité) | `run_full_review --pr https://github.com/PDasilva22/warden-template/pull/1 --max-llm-calls 8 --output reports/real_pr/warden1_llm` | NEW expliqués, décision non acceptable | 3 appels, 0 dégradé, `changes_required`/`high`, 3 NEW + 1 FIXED expliqués, check 25/0/0 | OK |
| R20 | PR GitHub réelle LLM (dépendances) | `run_full_review --pr https://github.com/jberteaud/pinky/pull/6 --max-llm-calls 6 --output reports/real_pr/pinky6_llm` | cycle étendu expliqué, décision non acceptable | 4 appels, 0 dégradé, `changes_required`/`high`, cycle 2→5 vérifié, check 23/0/0 | OK |
| R21 | PR GitHub réelle LLM (règles sécurité étendues) | `run_full_review --pr https://github.com/algodelinux/Cubic/pull/1 --max-llm-calls 8 --output reports/real_pr/cubic1_llm` | `os.system`/`pickle` FIXED, MD5 EXISTING, dette expliquée | 3 appels, 0 dégradé, `changes_required`/`high`, 7 FIXED (6 `os.system`, 1 `pickle`) + 3 EXISTING MD5, 17 constats corrélés (5 NEW, 5 MODIFIED, 7 FIXED), check 25/0/0 ; hors ligne 12/0/0 | OK |
| R22 | Profil Sécurité registre + local | `check_security_setup.py --strict` packs seuls puis combiné ; `SEMGREP_CONFIGS="config/semgrep/local_rules.yaml,p/security-audit,p/secrets,p/python" run_full_review ... --no-llm --output reports/real_pr/cubic1_offline_registry` | couverture réelle des packs, PR réelle contrôlée | packs seuls 8/12 (code 2) ; combiné 12/12 (code 0) ; Cubic#1 15 constats (9 FIXED, 6 EXISTING MD5), `pickle.dumps` :1567 en plus, check 12/0/0 | OK |

## 2. Interface Flask locale

| # | Fonctionnalité | Scénario | Attendu | Résultat réel | Statut |
|---|---|---|---|---|---|
| U1 | Démarrage local | `python scripts/run_ui.py --host 127.0.0.1 --port 5055` + `GET /` | 200, formulaire | 200, formulaire `pr_url` présent, CSP et `X-Frame-Options: DENY` | OK |
| U2 | Validation locale | 10 soumissions invalides (`tests/ui/test_app.py`) + `POST /reviews` URL invalide | 400, aucun job, aucun appel runner | 400, aucun job créé | OK |
| U3 | Soumission immédiate | formulaire valide avec runner contrôlé | 303 < 2 s, job `queued` puis `running` | vérifié par tests (23 passés) | OK |
| U4 | Suivi et rapports | `GET /reviews/<id>`, `/report`, `/download/<name>` | état, progression, 4 téléchargements | vérifié par tests | OK |
| U5 | Téléchargement sûr | noms inconnus, `../`, chemins falsifiés | 404/400, aucun fichier hors dossier | vérifié par tests | OK |
| U6 | Reprise après arrêt | `job.json` resté `running` au démarrage | `status=error`, `interrupted=True`, message de reprise | vérifié par tests | OK |
| U7 | Conflit / absence de rapports | même PR active, rapports manquants | 409 / message sans exception | vérifié par tests | OK |
| U8 | Pas de fuite de secrets | erreur runner contenant un token | HTML masqué `[REDACTED]` | vérifié par tests | OK |
| U9 | Tableau de bord benchmarks | `GET /benchmarks`, `/benchmarks/agents`, `/benchmarks/history` | synthèse, agents, historique sans recalcul | 200, valeurs persistées, aucun score global mixte ; tests dédiés | OK |
| U10 | Pages par tâche | `GET /benchmarks/cls`, `/msg`, `/ref`, `/swebench/swebench_static` | graphiques/tableaux + définitions + limites + exemples | 200, valeurs persistées (`cls` F1 0.5000, SWE `0.2000`, `resolved_confirmed`), liens détail | OK |
| U11 | Sécurité des rapports | identifiants inconnus, `../`, chemin hors dossier, lien symbolique | 404/erreur, aucun fichier hors zone autorisée | tests `resolve_report_path` et routes, aucun secret divulgué | OK |
| U12 | États de chargement | rapport absent, JSON corrompu, rapport vide, ancien schéma | message d'erreur/vide/partiel explicite, jamais zéro affiché | tests dédiés ; anciens rapports `cls_200` et `ref_llm` partiels | OK |
| U13 | Dénominateur nul | précision/F1 indéfinis | métrique masquée avec explication | test dédié (`<td>Précision</td>` absent) | OK |
| U14 | Détail d'un exemple | `/benchmarks/<task>/<report_id>/instance/<index>` | champs et tables persistés, précédent/suivant | test MSG/CLS/SWE + réel consulté | OK |
| U15 | Navigateur intégré | snapshot d'accessibilité de `/benchmarks`, `/benchmarks/cls`, `/benchmarks/swebench/swebench_static` | contenu attendu rendu | vérifié (capture visuelle indisponible : surface masquée) | OK (structurel) |
| U16 | Chaînage automatique revue → datasets | case `run_datasets` (cochée par défaut) + tests Flask | revue terminée puis 5 tâches datasets séquentielles, statut job `running` puis `done` | vérifié par `tests/ui/test_dataset_pipeline.py` | OK |
| U17 | Rapports datasets par job | identifiants `prefix_slug_token`, liens `/benchmarks/<task>/<report_id>` | aucun écrasement, liens affichés uniquement pour tâches `done` | tests suite et Flask ; 5 rapports réels valides rendus (U20) | OK |
| U18 | Échec dataset isolé et secrets | panne simulée du runner datasets avec token | revue `done`, rapports téléchargeables, erreur masquée, aucun secret dans HTML/`job.json` | vérifié par tests dédiés | OK |
| U19 | Sérialisation entre PR | deux suites concurrentes avec verrou partagé | une seule suite active à la fois, les deux terminent `done` | test de concurrence dédié | OK |
| U20 | Smoke réel du pipeline | `DatasetSuiteRunner` sur job synthétique, limite 5, 5 tâches | cinq tâches `done`, rapports valides, journaux masqués, pages `/benchmarks` rendues | 686,41 s, 5 rapports valides (21 075/50 363/10 870/6 991/13 092 octets), 5 pages en 200, 0 secret dans les journaux ; portée : runner + rendu, chaînage Flask testé avec revue simulée | OK (local) |

## 3. CodeReviewer (évaluations indépendantes, sous-ensembles locaux)

| # | Tâche | Commande | Attendu | Résultat réel | Statut |
|---|---|---|---|---|---|
| C1 | Préparation locale | `python scripts/prepare_codereviewer_subsets.py --limit 30 --scan 300 --seed 0` | JSONL compacts, archives intactes | 30 enregistrements par tâche, ZIP non modifiées | OK (local) |
| C2 | MSG | `python scripts/run_codereviewer_msg_eval.py ... --output reports/eval/codereviewer_msg` | rapports + métriques séparées par agent | 30 échantillons, 0 erreur agent, 0 appariement (TP=0, FP=3, FN=30), rappel global 0.0, rappel adressable 0.0, précision borne basse 0.0 | OK (local) |
| C3 | CLS | `python scripts/run_codereviewer_cls_eval.py ... --output reports/eval/codereviewer_cls` | matrice, F1/MCC, IC, baseline | 30 évalués ; TP 6 / FP 3 / FN 9 / TN 12 ; F1 0,500, MCC 0,218, baseline F1 0,667 | OK (local) |
| C4 | REF déterministe | `python scripts/run_codereviewer_ref_eval.py ... --mode deterministic` | 30 `no_change` sans édition fournie | 30/30 `no_change`, 0 valide, syntaxe 28/30, comparaison référente exact 0 | OK (local) |
| C5 | REF LLM borné | `LLM_MODEL=gemini-3.5-flash-lite python scripts/run_codereviewer_ref_eval.py ... --limit 3 --mode llm --max-llm-calls 3` | au plus 3 appels, statuts honnêtes | 3 tentés : 1 `ok`, 1 `no_change`, 1 `invalid_edit`, valid rate 0.333, syntaxe 1.0 | OK (local) |
| C6 | Tests moteur / évaluateurs | `pytest tests/datasets/test_codereviewer_evaluators.py tests/datasets/test_refinement_engine.py` | indépendance MSG, CLS, REF, cas d'erreur | 26 tests passés | OK |
| C7 | Indépendance | `pytest tests/test_module_independence.py` | aucun import orchestration/langgraph/agents | tests passés | OK |
| C8 | Préparation 200 échantillons | `python scripts/prepare_codereviewer_subsets.py --limit 200 --scan 2000 --seed 0 --output-dir workspaces/eval/codereviewer_200` | 200 JSONL compacts par tâche, archives intactes | 200 enregistrements par tâche, ZIP non modifiées | OK (local) |
| C9 | MSG (200) | `python scripts/run_codereviewer_msg_eval.py --data workspaces/eval/codereviewer_200/msg_test_subset.jsonl --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_msg_200` | rapports + métriques | 200 chargés/utilisables, 0 exclusion, 0 erreur agent, 10 approximatifs ; 73 constats (56 `size`, 17 `complexity`), 0 appariement, TP=0, FP=73, FN=200, rappel 0,000, précision borne basse 0,000 | OK (local) |
| C10 | CLS (200) | `python scripts/run_codereviewer_cls_eval.py --data workspaces/eval/codereviewer_200/cls_test_subset.jsonl --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_cls_200` | matrice, F1/MCC, IC, baseline | 200 évalués, 0 exclusion, 0 erreur agent ; prévalence 0,520, taux d'alerte 0,180 ; TP=16, FP=20, FN=88, TN=76 ; exactitude 0,460, précision 0,444, rappel 0,154, F1 0,229, MCC −0,071 ; baseline toujours-alerter F1 0,684 | OK (local) |
| C11 | REF déterministe (200) | `python scripts/run_codereviewer_ref_eval.py --data workspaces/eval/codereviewer_200/ref_test_subset.jsonl --seed 0 --mode deterministic --output reports/eval/codereviewer_ref_200` | 200 `no_change`, syntaxe contrôlée | 200 `no_change`, 0 valide, syntaxe 188/200 valide (0,940), 0 exact, similarité moyenne 0,987 | OK (local) |
| C12 | MSG — rejeu matching (30/200) | `python scripts/run_codereviewer_msg_eval.py --from-results reports/eval/codereviewer_msg{,_200}/results.json ... --bootstrap 300` | diagnostics complets, par agent, sans LLM | 30 : 3 associations rejetées (`category_mismatch:1`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:1`), 0 appariée, 1 réf. adressable ; 200 : 73 rejetées (`category_mismatch:24`, `location_mismatch:4`, `similarity_too_low:1`, `similarity_too_low_for_unknown_category:44`), 16 adressables ; `technical_debt` 3/73 constats, `security` 0, précision `None` | OK (local) |
| C13 | CLS — définitions, ablations, sous-groupes | `run_codereviewer_cls_eval.py ...` (30) + inspection persistée | définitions, ablations exécutées, sous-groupes, bootstrap | classe positive `y=1`/`msg` non vide ; sans `technical_debt` : 0 TP, F1 `None` ; sans `security` : TP6/FP3/FN9/TN12 F1 0,500 ; 0 LLM ; langage/projet insuffisants, reconstruction exacte n=27 F1 0,571 ; bootstrap 300 graine 0 | OK (local) |
| C14 | REF — dimensions séparées | `run_codereviewer_ref_eval.py --mode deterministic` (30 et 200) | isolation, syntaxe, référence, tests fonctionnels indisponibles | `reference_target_passed_to_engine=false`, champs autorisés séparés ; syntaxe 28/30 et 188/200 ; exact 0, similarité 0,986/0,987 ; `functional_tests.available=false`, `executed=0` | OK (local) |
| C15 | Anciens rapports partiels | `reports/eval/codereviewer_cls_200/`, `codereviewer_ref_llm/` via Flask | lecture partielle sans recalcul | ancien schéma signalé, aucune métrique recalculée | OK |

## 4. SWE-bench (sous-ensemble de 5, harness officiel Docker)

| # | Étape | Commande | Attendu | Résultat réel | Statut |
|---|---|---|---|---|---|
| S1 | Lecture Parquet locale | tests loader + sélection sous-ensemble | 5 instances reproductibles | 5 instances `flask`/`requests` dans `workspaces/eval/swebench/subset.json` | OK |
| S2 | Diagnostic agents (Sécurité activée, règles locales étendues) | `python scripts/run_swebench_diagnosis.py ... --security --semgrep-config config/semgrep/local_rules.yaml` | 5 instances, 0 échec, 0 erreur agent | 5 évaluées, 0 échec, 0 erreur agent, 0 constat Sécurité actif ; rappel reverse 0.0 ; fausses alarmes forward 0.2 ; J = −0.2 | OK (local) |
| S3 | Génération de patchs | `python scripts/run_swebench_resolution.py ... --max-llm-calls 10` | patchs bornés ou erreur expliquée | 4 `ok`, 1 `llm_error` (prompt 12 411 > 12 000), 4 appels LLM, 4/5 patchs produits | OK (local) |
| S4 | Validation statique + états combinés | `python scripts/run_swebench_static_eval.py ... --harness-report reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json --output reports/eval/swebench_static` | application + syntaxe + périmètre + états officiels distincts | 4 générés, 1 vide, 4 applicables, 4 syntaxe valide, 4 exécutés, 1 passé, 3 échecs, 1 `resolved_confirmed`, 4 `resolution_not_confirmed`, 0 `validation_unavailable` ; taux génération 0,8, application 1,0, syntaxe 1,0, tests passés 0,25, résolution officielle 0,200 ; 2 dans le périmètre, 0 test touché, 0 chemin non sûr | OK (local) |
| S5 | Prérequis harness | `python scripts/run_swebench_resolution.py --check-env --harness-python .venv-swebench/Scripts/python.exe` | état réel | sortie 0 : Docker démon joignable, `swebench 5.0.2` dans `.venv-swebench`, 165 Go libres | OK |
| S6 | Harness officiel / résolution | `python scripts/run_swebench_resolution.py --evaluate-only --predictions reports/eval/swebench_resolution/predictions.jsonl --harness-dataset workspaces/eval/swebench/harness_subset.json --harness-python .venv-swebench/Scripts/python.exe --output reports/eval/swebench_resolution_harness --model-name agents-patchgen-gemini-3.5-flash-lite --run-id agents-pred-wrapper2-20261225 --max-workers 1` | tests cibles exécutés par le harness officiel | 5 soumis, 4 jugés, **1 résolu** (`pallets__flask-4169`), 3 non résolus (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`), 1 patch vide (`psf__requests-2873`), 0 erreur, 0 échec infra ; rapport officiel conservé | OK (local) |
| S7 | Tests statiques et wrapper Windows | `pytest tests/datasets/test_swebench_offline_eval.py tests/datasets/test_swebench_loader_workspace.py tests/datasets/test_swebench_resolution.py` | cas valide, syntaxe cassée, patch vide, Parquet, LF/UTF-8 Windows | tests passés (19 ciblés) | OK |
| S8 | Espaces, workspace et états | `pytest tests/datasets/test_swebench_spaces_states.py` | anti-fuite référence, commit exact, nettoyage, générateur traçable, seul harness confirme | tests passés (voir suite complète) | OK |

## 5. Critères de passage globaux

| # | Critère | Commande | Attendu | Résultat réel | Statut |
|---|---|---|---|---|---|
| G1 | Tests complets | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` | tous verts, skips justifiés | `503 passed in 557.57s (0:09:17)` — 0 échec, 0 skip (exécution parallèle au smoke réel Semgrep) | OK |
| G2 | Lint | `python -m ruff check .` | aucune erreur | `All checks passed!` (code 0, `.venv-swebench` exclu dans `pyproject.toml`) | OK |
| G3 | Imports / compilation | `python -m compileall -q src scripts tests config` + import des modules clés | aucune erreur | `compileall OK`, imports dont `src.ui.benchmarks`, `src.pipeline.dataset_suite`, `src.datasets.swe_bench.spaces` | OK |
| G4 | Configuration sans secret | `.gitignore` + scan des 2 valeurs sensibles `.env` dans `docs/`, `reports/`, `src/`, `tests/`, `scripts/` (hors `__pycache__`) | `.env` exclu, aucun secret dans les livrables | 444 fichiers scannés, 0 occurrence, aucune valeur affichée ; `.gitignore` contient `.env`, `.venv/`, `.venv-swebench/`, `workspaces/`, `reports/eval/`, `logs/run_evaluation/` | OK |
| G5 | Check sécurité locale | `python scripts/check_security_setup.py --config config/semgrep/local_rules.yaml --strict` | contrôle réussi | 13 règles, 12/12 extraits vulnérables détectés, `clean.py` propre, code 0 | OK |
| G6 | Check LLM | `LLM_MODEL=gemini-3.5-flash-lite python scripts/check_llm_setup.py --model gemini-3.5-flash-lite --no-list --timeout 30` | 1 appel court réussi, clé non affichée | réussi en 2,1 s, clé « présente » seulement | OK (modèle de repli) |
| G7 | Aucune fuite de secrets | recherche de motifs dans docs/rapports/logs + tests redaction | aucun secret réel | aucun secret affiché ; valeurs `.env` jamais imprimées | OK |

## 6. Limites explicites

- SWE-bench : harness officiel exécuté sur **5 instances seulement** (4 jugées, 1 patch vide) : 1 résolution confirmée (`pallets__flask-4169`), 3 non résolues. Ce n'est pas un classement SWE-bench et le résultat mesure le générateur de patchs + LLM, pas les quatre agents de revue. Le sous-ensemble local historique ne contenait pas les champs requis par `swebench 5.x` ; un JSON dérivé a été préparé depuis le dataset Hugging Face officiel sans modifier les archives.
- CodeReviewer : sous-ensembles locaux de 30 et 200 échantillons par tâche (3 pour REF LLM) ;
  similarité MSG lexicale ; `valid_refinement_rate` n'est pas un taux de résolution fonctionnelle.
- Revue LLM complète : le premier modèle configuré `gemini-3.8-flash` était indisponible (504/503) ;
  le `.env` actuel pointe sur `gemini-3.5-flash-lite` et les revues LLM réelles `test_llm_bounded` et
  `test_llm_configured` passent 19/0/0. Le scénario PR F complet reste à exécuter en LLM réel par
  l'utilisateur après création de la PR GitHub.
- Flask : serveur de développement local sans authentification ; ne pas l'exposer publiquement.
- Pipeline automatique datasets : les métriques portent sur des sous-ensembles locaux fixes et sont
  indépendantes de la PR soumise ; la limite CodeReviewer est 5 par défaut (`DATASET_PIPELINE_LIMIT`,
  jusqu'à 30 pour retrouver les sous-ensembles validés, avec un temps Semgrep beaucoup plus long).
  Mesure réelle à 5 échantillons : **686,41 s (~11 min 26 s)** pour les cinq tâches (MSG 126,3 s,
  CLS 254,6 s, diagnostic SWE 293,2 s, statique 10,4 s, REF 1,6 s). Le harness Docker n'est pas
  relancé automatiquement : la résolution officielle n'est confirmée que si un rapport harness
  persistant est trouvé. Un échec dataset est signalé sans invalider la revue. Le smoke réel couvre
  le runner et le rendu des rapports ; le chaînage Flask complet est validé par tests avec revue
  simulée, pas par une revue LLM réelle suivie du pipeline.
- PR réelles : échantillon de 6 PR publiques (3 en LLM) ; l'absence d'alerte sécurité ne prouve pas
  l'absence de vulnérabilité (13 règles locales heuristiques, pas les packs complets du registre) ;
  `TYPE_CHECKING` encore compté comme dépendance (PR Renaissance #141 sans crédit FIXED). Résultats
  de validation qualitative préalable, pas un benchmark de dataset.
