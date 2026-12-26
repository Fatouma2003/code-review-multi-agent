# Évaluation SWE-bench (sous-ensemble local, harness officiel)

Ce document distingue **quatre niveaux** qui ne se substituent jamais l'un à l'autre :

| Niveau | Question | Juge | Docker | Statut dans cet environnement (2026-12-25) |
|---|---|---|---|---|
| Diagnostic | les agents statiques repèrent-ils une régression réelle ? | agents + correctif de référence | non | **exécuté** sur 5 instances |
| Génération de patch | le composant de résolution produit-il un patch applicable ? | `git apply`, comparaison indicative | non | **exécuté** sur 5 instances (4 patchs produits) |
| Validation statique | le patch s'applique-t-il, est-il syntaxiquement valide, dans le périmètre ? | parseur + git, **sans exécuter les tests** | non | **exécuté** sur les 5 instances |
| Validation par tests | le patch corrige-t-il réellement le bug ? | **harness officiel SWE-bench** | oui | **exécuté** : 5 soumis, 4 jugés, **1 résolu**, 3 non résolus, 1 patch vide, 0 erreur |

**Résolution confirmée par tests : 1 instance sur 5 (`pallets__flask-4169`).** Ce résultat concerne le
composant de génération de patchs + LLM, pas les quatre agents de revue. Un patch qui s'applique
proprement et dont la syntaxe est valide ne prouve pas la correction fonctionnelle ; seul le rapport du
harness officiel fait foi. Cinq instances ne constituent pas un classement SWE-bench et le taux 0,2 ne
doit pas être extrapolé.

## 1. Données locales et sous-ensemble

Les archives Parquet SWE-bench sont restées intactes sous `datasets/raw/swebench/` :
`dev-00000-of-00001.parquet` (225 lignes) et `test-00000-of-00001.parquet` (2 294 lignes, 12 dépôts).
`src/datasets/swe_bench/loader.py` lit Parquet en flux via `pyarrow` (sans tout charger en mémoire), ainsi
que JSON/JSONL. Aucune archive complète n'a été envoyée à un service externe.

Sous-ensemble reproductible (`workspaces/eval/swebench/subset.json`), choisi sur le **test** réel par
`scripts/select_swebench_subset.py` (dépôts `pallets/flask` et `psf/requests`, 1 fichier de correctif,
≤ 30 lignes, `--count 5 --seed 0`) :

`pallets__flask-4169`, `psf__requests-1888`, `psf__requests-2466`, `psf__requests-2873`,
`psf__requests-4718`.

## 2. Prérequis et intégration du harness officiel

Commande de contrôle :

```bash
python scripts/run_swebench_resolution.py --check-env \
    --harness-python .venv-swebench/Scripts/python.exe
```

Résultat réel (code de sortie 0) :

- Docker CLI 29.2.0, démon **démarré et joignable** (`docker info` OK) ;
- paquet `swebench==5.0.2` installé dans un environnement isolé **`.venv-swebench/`** (le `.venv/`
  du projet n'a pas été modifié) ;
- espace disque : 165 Go libres ; mémoire non mesurable par le contrôle (machine observée : 15,7 Go) ;
- `.venv-swebench/` et `logs/run_evaluation/` sont ajoutés au `.gitignore`.

Le sous-ensemble local historique `subset.json` (extrait des Parquet) ne contient pas les champs
`image`, `eval_script`, `eval_type` et `log_parser` requis par `swebench 5.0.2`. Le script
`scripts/prepare_swebench_harness_subset.py` sélectionne les **mêmes** `instance_id` dans le jeu
Hugging Face officiel `SWE-bench/SWE-bench` (split `test`, lecture en flux) et écrit le JSON dérivé
`workspaces/eval/swebench/harness_subset.json` (5 enregistrements au schéma complet, avec notamment
`swebench/sweb.eval.x86_64.<repo>-<id>:latest`). Les archives Parquet d'origine ne sont ni déplacées,
ni modifiées, ni recompressées.

### Correctif Windows du lanceur du harness

Le harness officiel s'exécute dans des conteneurs Linux mais écrit ses fichiers depuis Windows. Deux
artefacts ont été observés et corrigés dans le projet, sans modifier le paquet officiel :

1. `eval.sh` et `patch.diff` étaient écrits en CRLF (`Path.write_text` sous Windows), ce qui faisait
   échouer `bash` dans le conteneur (`set: pipefail\r`, `conda activate testbed\r`) ;
2. `test_output.txt` et `report.json` étaient ouverts sans encodage (cp1252), provoquant
   `UnicodeEncodeError` / `UnicodeDecodeError` sur les caractères produits par pytest.

`src/datasets/swe_bench/_harness_entry.py` force les fins de ligne LF pour `eval.sh`/`patch.diff` et
l'UTF-8 en lecture et en écriture pour `test_output.txt`, `report.json` et `run_instance.log`, puis
délègue au module officiel `swebench.harness.run_evaluation`. `src/datasets/swe_bench/harness.py`
sélectionne automatiquement ce lanceur sous Windows. Un gold-check réel sur `pallets__flask-4169` a
renvoyé `1/1 résolu`, puis le harness complet via le wrapper a jugé les instances sans erreur
d'encodage (test de non-régression : `tests/datasets/test_swebench_resolution.py`).

## 3. Diagnostic des agents (`reports/eval/swebench_diagnosis/results.json`)

Commande (réexécutée avec l'agent Sécurité explicitement activé et les règles locales étendues) :
```bash
python scripts/run_swebench_diagnosis.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --security \
    --semgrep-config config/semgrep/local_rules.yaml \
    --output reports/eval/swebench_diagnosis
```
Chaque instance est revue deux fois : **reverse** (le correctif est inversé → régression réelle) et
**forward** (le correctif est appliqué → une alerte serait une fausse alarme). Agents actifs :
`technical_debt`, `dependency`, `security` ; aucun appel LLM.

Résultat réel : 5 instances évaluées, 0 échec, aucune erreur d'agent (y compris Sécurité ; 0 constat
Sécurité actif sur ces 5 correctifs historiques Flask/Requests).

| Métrique | Valeur |
|---|---:|
| Taux d'alerte reverse (rappel) | 0.0 |
| Taux de fausse alarme forward | 0.2 (1/5) |
| Discrimination (Youden J = rappel − fausses alarmes) | −0.2 |
| Localisation reverse dans un hunk du correctif | 0.0 |
| Fichier du correctif touché en reverse | 0.0 |
| Ligne de base « toujours alerter » | rappel 1.0, fausses alarmes 1.0, J = 0 |

La seule alerte est une fausse alarme forward sur `psf__requests-2466` : dette technique
`long_function` sur `VendorAlias.load_module` (`requests/packages/__init__.py`, ligne 42). Les autres
scénarios n'ont produit aucun constat actif. Les agents sont des analyseurs statiques (taille, complexité,
graphe d'imports, Semgrep) ; la plupart des bugs SWE-bench sont sémantiques et hors de leur portée.
Une absence d'alerte n'est pas une preuve d'absence de problème.

## 4. Génération de patch (`reports/eval/swebench_resolution/`)

`src/datasets/swe_bench/patch_generator.py` est un composant ajouté pour l'évaluation : il localise les
fichiers (TF-IDF énoncé ↔ chemins), demande au LLM des éditions exactes chercher/remplacer, refuse les
motifs absents ou multiples, produit le diff avec `git diff`, valide `git apply --check` et interdit de
modifier les tests. Les quatre agents de revue eux-mêmes ne corrigent pas.

Commande exécutée (plafond strict de 10 appels LLM ; variable `LLM_MODEL` surchargée **pour la commande
seulement**, le `.env` n'a pas été modifié) :
```bash
LLM_MODEL=gemini-3.5-flash-lite python scripts/run_swebench_resolution.py \
    --dataset workspaces/eval/swebench/subset.json --repos-dir workspaces/eval/swebench/repos \
    --max-llm-calls 10 --output reports/eval/swebench_resolution
```
Motif du repli de modèle : le modèle configuré `gemini-3.8-flash` a échoué en appel contrôlé
(504 `DEADLINE_EXCEEDED` à 30 s puis 503 `UNAVAILABLE`, forte demande) et `gemini-2.5-flash` a renvoyé
404 (indisponible). `gemini-3.5-flash-lite`, listé par le fournisseur, a répondu en 2,9 s.

Résultat réel (`meta.model_name = agents-patchgen-gemini-3.5-flash-lite`) :

| Instance | Statut génération | Fichier(s) du patch généré | Fichier(s) du correctif de référence |
|---|---|---|---|
| `pallets__flask-4169` | ok (13 lignes) | `src/flask/cli.py` | `src/flask/cli.py` |
| `psf__requests-1888` | ok (13 lignes) | `requests/packages/urllib3/contrib/pyopenssl.py` | `requests/sessions.py` |
| `psf__requests-2466` | ok (20 lignes) | `requests/packages/chardet/__init__.py` | `requests/packages/__init__.py` |
| `psf__requests-2873` | **llm_error** : prompt 12 411 tokens estimés > limite 12 000 | — (patch vide) | `requests/utils.py` |
| `psf__requests-4718` | ok (20 lignes) | `requests/sessions.py` | `requests/sessions.py` |

- 5 instances, **4 patchs générés**, 1 échec LLM conservé et documenté ; 4 appels LLM consommés ;
- `valid_patch_rate = 0.8` (patch généré et appliqué proprement, **pas** résolution) ;
- `resolution.status = not_evaluated`, raison « harness non demandé (`--run-harness`) » dans
  `results.json` de génération ; le jugement par tests est consigné séparément ci-dessous ;
- `predictions.jsonl` est au format officiel (`instance_id`, `model_name_or_path`, `model_patch`), l'instance
  en échec étant soumise avec un patch vide (non résolue dans le dénominateur).

## 5. Validation statique hors Docker (`reports/eval/swebench_static/results.json`)

Commande :
```bash
python scripts/run_swebench_static_eval.py \
    --dataset workspaces/eval/swebench/subset.json \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --generation-results reports/eval/swebench_resolution/results.json \
    --repos-dir workspaces/eval/swebench/repos \
    --harness-report reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json \
    --output reports/eval/swebench_static
```
Chaque patch est appliqué dans un worktree temporaire du `base_commit` ; les fichiers Python modifiés
sont parsés avec Tree-sitter. Le rapport régénéré le 2026-12-25 combine la validation statique et le
rapport officiel persisté (`meta.harness.status="evaluated"`) : les états `patch_generated`,
`patch_empty`, `patch_applicable`, `syntax_valid`, `tests_executed`, `tests_passed`,
`tests_failed`, `resolved_confirmed`, `resolution_not_confirmed` et `validation_unavailable` sont
comptés séparément (voir section 9). Seul le harness confirme une résolution.

| Compteur | Valeur |
|---|---:|
| Instances chargées / préparées / avec correctif de référence | 5 / 5 / 5 |
| Prédictions soumises | 5 |
| Patchs générés / vides | 4 / 1 |
| Patchs s'appliquant proprement (`git apply --check`) | 4 |
| Patchs syntaxiquement valides (fichiers Python modifiés) | 4 |
| Validation syntaxique non vérifiée | 0 |
| Patchs dans le périmètre du correctif de référence | 2 |
| Patchs touchant des tests | 0 |
| Patchs avec chemins non sûrs | 0 |
| Patchs comparables au correctif de référence | 4 |
| Patchs sur les mêmes fichiers que la référence | 2 |

Taux (parmi les patchs générés) : génération 0.8, application propre 1.0, syntaxe valide 1.0, mêmes
fichiers que la référence 0.5. Les similarités textuelles avec le correctif de référence sont faibles
(similarité de lignes 0,10–0,25) et `exact_patch_match` est faux pour les 4 patchs. La validation par
tests ci-dessous montre que l'application propre et la syntaxe ne suffisent pas à conclure.

## 6. Harness officiel — résultats par tests (`reports/eval/swebench_resolution_harness/`)

Commande exécutée :

```bash
python scripts/prepare_swebench_harness_subset.py \
    --ids-from workspaces/eval/swebench/subset.json \
    --output workspaces/eval/swebench/harness_subset.json

python scripts/run_swebench_resolution.py --evaluate-only \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --harness-dataset workspaces/eval/swebench/harness_subset.json \
    --harness-python .venv-swebench/Scripts/python.exe \
    --output reports/eval/swebench_resolution_harness \
    --model-name agents-patchgen-gemini-3.5-flash-lite \
    --run-id agents-pred-wrapper2-20261225 --max-workers 1
```

Rapport officiel conservé :
`reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`
(journal : `reports/eval/swebench_resolution_harness/harness_run_final.log`). Le harness construit les
images/conteneurs officiels, applique le patch, exécute la suite de tests et compare `FAIL_TO_PASS` et
`PASS_TO_PASS`.

### 6.1 Métriques globales du rapport officiel

| Compteur | Valeur |
|---|---:|
| Instances soumises | 5 |
| Instances complétées / jugées | 4 |
| **Résolues** | **1** (`pallets__flask-4169`) |
| Non résolues | 3 (`psf__requests-1888`, `psf__requests-2466`, `psf__requests-4718`) |
| Patchs vides | 1 (`psf__requests-2873`) |
| Erreurs d'évaluation | 0 |
| Échecs d'infrastructure | 0 |
| Taux de résolution (résolues / soumises) | 1/5 = 0,200 |

### 6.2 Détail par instance

| Instance | Patch appliqué | `FAIL_TO_PASS` | `PASS_TO_PASS` | Résolu |
|---|---|---|---|---|
| `pallets__flask-4169` | oui | 1/1 | 24/24 | **oui** |
| `psf__requests-1888` | oui | 7/7 | 103/105 (2 échecs) | non (régression de tests existants) |
| `psf__requests-2466` | oui | 5/7 (2 échecs) | 140/143 (3 échecs) | non |
| `psf__requests-2873` | — (patch vide) | non exécuté | non exécuté | non |
| `psf__requests-4718` | oui | 0/4 (4 échecs) | 121/121 | non |

Détail des échecs :

- `psf__requests-1888` : les 7 tests `FAIL_TO_PASS` passent, mais 2 tests `PASS_TO_PASS` échouent
  (`test_POSTBIN_GET_POST_FILES_WITH_DATA`, `test_pyopenssl_redirect`) ;
- `psf__requests-2466` : 2 tests `FAIL_TO_PASS` échouent
  (`test_auth_is_stripped_on_redirect_off_host`, `test_vendor_aliases`) et 3 tests `PASS_TO_PASS`
  échouent (`test_POSTBIN_GET_POST_FILES_WITH_DATA`, `test_mixed_case_scheme_acceptable`,
  `test_pyopenssl_redirect`) ;
- `psf__requests-4718` : les 4 tests `FAIL_TO_PASS` échouent
  (`test_should_strip_auth_host_change`, `test_should_strip_auth_http_downgrade`,
  `test_should_strip_auth_https_upgrade`, `test_should_strip_auth_port_change`) ; tous les
  `PASS_TO_PASS` réussissent ;
- `psf__requests-2873` : patch vide (échec de génération par limite de prompt), non jugé et compté
  non résolu dans le dénominateur.

### 6.3 Lecture honnête

- **Une résolution est confirmée par les tests** : `pallets__flask-4169` (le patch généré passe le test
  cible et ne casse pas les tests existants). C'est le seul `resolved: true` du rapport officiel.
- Pour les 3 autres instances jugées, le patch s'applique et la syntaxe est valide, mais des tests
  cibles ou existants échouent : ce ne sont pas des résolutions, malgré la validation statique
  favorable. Cela illustre la distinction entre « patch applicable/syntaxiquement valide » et « bug
  corrigé ».
- Ce résultat valide l'installation complète du harness officiel sur Windows/Docker et mesure le
  composant de génération de patchs avec le modèle de repli borné ; il ne mesure pas les quatre agents
  de revue et ne constitue pas un score SWE-bench généralisable (n = 5).

## 7. Limites

- **Taille** : 5 instances seulement (4 jugées, 1 patch vide) ; IC très larges, aucun classement
  SWE-bench, aucun taux extrapolable.
- **Périmètre** : la résolution SWE-bench concerne le générateur de patchs + LLM, pas les agents de
  revue ; le diagnostic statique des agents reste à rappel reverse 0,0 sur ce sous-ensemble.
- **Modèle** : génération effectuée avec `gemini-3.5-flash-lite` par surcharge de commande (modèle de
  repli borné à 10 appels) ; le modèle initialement configuré `gemini-3.8-flash` était indisponible
  (504/503). Le `.env` n'a pas été modifié.
- **Validation statique** : ne couvre que les fichiers Python effectivement modifiés et ne remplace pas
  les tests.
- **Comparaison au correctif de référence** : indicative, pas une vérité ; une correction alternative
  est possible.
- **Prompt trop volumineux** : `psf__requests-2873` a échoué proprement (`llm_error`) plutôt que d'être
  tronqué silencieusement ou d'envoyer les archives complètes.
- **Windows** : le lanceur du harness doit être utilisé via le script du projet (ou le wrapper
  `_harness_entry.py`) pour forcer LF et UTF-8 ; une exécution directe de `swebench.harness.run_evaluation`
  sous Windows reproduit les erreurs CRLF/cp1252.

## 8. Reproduction

```bash
# Prérequis (Docker démarré, .venv-swebench installé avec swebench==5.0.2)
python scripts/run_swebench_resolution.py --check-env \
    --harness-python .venv-swebench/Scripts/python.exe

# Sous-ensemble au schéma complet (lecture en flux du dataset Hugging Face officiel)
.venv-swebench/Scripts/python.exe scripts/prepare_swebench_harness_subset.py \
    --ids-from workspaces/eval/swebench/subset.json \
    --output workspaces/eval/swebench/harness_subset.json

# Diagnostic, génération, validation statique
python scripts/run_swebench_diagnosis.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --security \
    --semgrep-config config/semgrep/local_rules.yaml --output reports/eval/swebench_diagnosis
python scripts/run_swebench_resolution.py --dataset workspaces/eval/swebench/subset.json \
    --repos-dir workspaces/eval/swebench/repos --max-llm-calls 10 \
    --output reports/eval/swebench_resolution
python scripts/run_swebench_static_eval.py --dataset workspaces/eval/swebench/subset.json \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --generation-results reports/eval/swebench_resolution/results.json \
    --repos-dir workspaces/eval/swebench/repos --output reports/eval/swebench_static

# Jugement par le harness officiel (Docker requis)
python scripts/run_swebench_resolution.py --evaluate-only \
    --predictions reports/eval/swebench_resolution/predictions.jsonl \
    --harness-dataset workspaces/eval/swebench/harness_subset.json \
    --harness-python .venv-swebench/Scripts/python.exe \
    --output reports/eval/swebench_resolution_harness \
    --model-name agents-patchgen-gemini-3.5-flash-lite \
    --run-id agents-pred-wrapper2-20261225 --max-workers 1
```

Le taux de résolution ne doit être lu que dans le rapport écrit par le harness officiel.

## 9. Compléments 20–22 — séparation, workspace, PatchGenerator et états officiels

### 9.1 Espaces génération / évaluation

- `src/datasets/swe_bench/spaces.py` : `split_instance()` produit une `GenerationInstance`
  (`instance_id`, `repo`, `base_commit`, `problem_statement`, contexte, fichiers autorisés,
  diagnostic, configuration générateur) et une `EvaluationReference` séparée (patch de référence,
  tests, harness, comparaisons post-génération). `assert_generation_isolation()` refuse tout champ
  interdit dans l'espace de génération.
- `PatchGenerator` (composant indépendant, pas un cinquième agent de revue) ne reçoit que la vue de
  génération ; aucun prompt, objet partagé, log ou contexte ne contient le patch/tests de référence.
  Tests automatiques anti-fuite : `tests/datasets/test_swebench_spaces_states.py`
  (`test_split_exposes_no_reference_in_generation_space`,
  `test_generator_never_sees_reference_even_if_object_carries_it`,
  `test_generator_accepts_generation_only_proxy`).
- Le diagnostic des agents (`reports/eval/swebench_diagnosis/results.json`) reste traçable :
  5 instances, 0 échec, 0 erreur agent, `reverse_flag_rate=0.0`,
  `forward_false_alarm_rate=0.2`, `discrimination_youden_j=-0.2`, `reverse_localization_rate=0.0`.
  Ce résultat mesure les analyseurs statiques, pas la résolution.

### 9.2 Workspace et génération de patchs

- `workspace.py` : clone/cache par dépôt avec vérification du `base_commit` demandé, worktree isolé
  exactement à ce commit (`HEAD` vérifié), nettoyage systématique, erreurs typées
  (`RepositoryUnavailableError`, `CommitNotFoundError`, `WorkspaceVerificationError`) sans laisser
  de worktree résiduel ; les dépôts originaux ne sont jamais modifiés.
- `PatchGenerator` (`patch_generator.py`) : interface dédiée, éditions bornées aux fichiers autorisés,
  refus des chemins dangereux/tests, génération d'un diff unifié, puis vérification séparée
  (`verify_generated_patch`) de la non-vacuité, de l'applicabilité et des fichiers autorisés.
- Résultat réel persisté (`reports/eval/swebench_resolution/results.json`) : 5 tentatives,
  4 `ok`, 1 `llm_error` (prompt estimé 12 411 > limite 12 000 pour `psf__requests-2873`),
  4 patchs produits (`predictions.jsonl`). Chaque résultat conserve fichiers ciblés, explication,
  hypothèses, erreurs et informations de génération. Applicabilité et syntaxe ne signifient pas
  résolution.

### 9.3 États de validation officiels (rapport combiné `reports/eval/swebench_static/results.json`)

Définitions dans `src/datasets/swe_bench/states.py` ; le rapport officiel du harness
(`reports/eval/swebench_resolution_harness/harness/agents-patchgen-gemini-3.5-flash-lite.agents-pred-wrapper2-20261225.json`)
est la seule source de `resolved_confirmed`.

| État | Compteur | Définition / portée |
|---|---:|---|
| `patch_generated` | 4 | Patch non vide produit pour l'instance |
| `patch_empty` | 1 | Aucun patch produit (`psf__requests-2873`) |
| `patch_applicable` | 4 | `git apply --check` réussi sur le `base_commit` |
| `patch_not_applicable` | 0 | Échec d'application |
| `syntax_valid` | 4 | Fichiers Python modifiés parsés avec succès |
| `syntax_invalid` | 0 | Erreur de syntaxe |
| `tests_executed` | 4 | Tests exécutés par le harness officiel |
| `tests_passed` | 1 | Instance résolue par le harness |
| `tests_failed` | 3 | Tests cibles/existants en échec |
| `resolved_confirmed` | 1 | `pallets__flask-4169` confirmé par le harness |
| `resolution_not_confirmed` | 4 | 3 échecs de tests + 1 patch vide |
| `validation_unavailable` | 0 | Aucune instance non évaluable dans ce sous-ensemble |

Dénominateurs et taux distincts persistés (`validation.denominators`, `validation.rates`) :
5 instances totales ; taux de génération 0,800 ; application parmi les générés 1,000 ; syntaxe
parmi les applicables 1,000 ; tests passés parmi les jugés par le harness 1/4 = 0,250 ; résolution
officielle parmi les soumis 1/5 = 0,200. `meta.harness` : statut `evaluated`, 1 résolution
confirmée, 4 instances jugées. Les taux statiques (génération, application, syntaxe) ne sont jamais
fusionnés avec le taux de résolution. Le rapport ne contient pas de clé `validation.instances` :
l'état de chaque instance est persisté dans `instances[].official_validation`,
`confirmed_resolution` et `validation_states`.

