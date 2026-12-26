# Évaluation CodeReviewer — MSG, CLS et REF

Les trois tâches du benchmark CodeReviewer (Li et al., 2022) sont évaluées par des modules et scripts
**séparés**, sans jamais importer le workflow de revue (`tests/test_module_independence.py`). Les
résultats ci-dessous sont **réellement exécutés** sur des sous-ensembles locaux extraits des archives de
test fournies ; ils ne sont pas extrapolables au dataset complet.

## 1. Données et préparation locale

Les archives originales restent intactes (aucune extraction complète, aucune modification). Le script
`scripts/prepare_codereviewer_subsets.py` lit en flux les 300 premiers enregistrements de chaque
membre ZIP et tire un échantillon reproductible par réservoir (`--limit 30 --scan 300 --seed 0`) :

| Tâche | Archive / membre | Fichier produit | Taille | Enregistrements |
|---|---|---|---|---|
| MSG | `Comment_Generation.zip` → `Comment_Generation/msg-test.jsonl` | `workspaces/eval/codereviewer/msg_test_subset.jsonl` | ~856 Ko | 30 |
| CLS | `Diff_Quality_Estimation.zip` → `Diff_Quality_Estimation/cls-test.jsonl` | `workspaces/eval/codereviewer/cls_test_subset.jsonl` | ~1,8 Mo | 30 |
| REF | `Code_Refinement.zip` → `Code_Refinement/ref-test.jsonl` | `workspaces/eval/codereviewer/ref_test_subset.jsonl` | ~430 Ko | 30 |

Commande :

```bash
python scripts/prepare_codereviewer_subsets.py --limit 30 --scan 300 --seed 0
```

Un second tirage plus large (200 échantillons par tâche, 2 000 lignes scannées en flux par ZIP,
même graine 0, archives intactes) a été préparé pour vérifier le comportement à plus grande échelle :

```bash
python scripts/prepare_codereviewer_subsets.py --limit 200 --scan 2000 --seed 0 \
    --output-dir workspaces/eval/codereviewer_200
# -> workspaces/eval/codereviewer_200/{msg,cls,ref}_test_subset.jsonl (200 lignes chacun)
```

## 2. MSG — génération de commentaires (niveau commentaire)

Évaluateur : `src/datasets/code_reviewer/evaluate_msg.py` ; script : `scripts/run_codereviewer_msg_eval.py`.
Le rappel par agent est recalculé sur ses propres constats ; l'appariement exige localisation (hunk),
catégorie compatible et similarité lexicale TF-IDF. Aucun appel LLM : les textes déterministes des
constats sont comparés aux commentaires de référence.

```bash
python scripts/run_codereviewer_msg_eval.py --data workspaces/eval/codereviewer/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_msg
```

Résultats réels (`reports/eval/codereviewer_msg/`, 2026-12-24) :

- 30 échantillons chargés, 30 utilisables, 30 avec commentaire de référence, aucune exclusion, aucune
  erreur d'agent ; 1 reconstruction approximative (absence de `oldf`).
- 30 commentaires de référence, 3 constats prédits, **0 paire appariée**.
- TP = 0, FP = 3, FN = 30 ; rappel global = 0,000 (IC95 [0,000 ; 0,000]) ; rappel « adressable »
  (n = 1) = 0,000 ; précision (borne inférieure) = 0,000 ; F1 = 0,000.
- Les 3 constats viennent de l'agent Dette technique, catégorie `size` (aucune référence `size` dans
  ce tirage) ; l'agent Sécurité n'a produit aucun constat sur ces 30 fragments.
- Les 3 lignes candidates de `matches.csv` sont rejetées avec un motif explicite
  (`category_mismatch`, `similarity_too_low_for_unknown_category`, `similarity_too_low`).

Interprétation prudente : ce tirage met surtout en évidence l'écart entre commentaires humains
(nommage, logique, questions) et analyseurs statiques. Un rappel nul sur 30 échantillons ne prouve pas
que les agents sont inutiles ; la précision nulle est une **borne inférieure** (un constat non apparié
peut être un vrai problème non commenté). Les détails complets sont dans `summary.md`, `results.json`
et `matches.csv`.

## 3. CLS — estimation de qualité de diff (labels binaires `y`)

Évaluateur : `src/datasets/code_reviewer/evaluate_cls.py` ; script : `scripts/run_codereviewer_cls_eval.py`.
Prédiction : au moins un constat actif (`NEW`/`MODIFIED`) de gravité ≥ `MEDIUM` dans le hunk ; un
échantillon avec erreur d'agent est exclu, jamais compté comme négatif.

```bash
python scripts/run_codereviewer_cls_eval.py --data workspaces/eval/codereviewer/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 --output reports/eval/codereviewer_cls
```

Résultats réels (`reports/eval/codereviewer_cls/`, 2026-12-24) :

- 30 échantillons évalués, 0 erreur d'agent, 0 label manquant, 0 exclusion.
- Prévalence = 0,500 (15 hunks positifs / 15 négatifs) ; taux d'alerte = 0,300.
- Matrice de confusion : **TP = 6, FP = 3, FN = 9, TN = 12**.
- Exactitude 0,600 ; précision 0,667 ; rappel 0,400 ; F1 0,500 ; MCC 0,218.
- IC95 bootstrap (300 rééchantillonnages, graine 0) : F1 [0,200 ; 0,696], MCC [−0,134 ; 0,528],
  précision [0,308 ; 0,917], rappel [0,143 ; 0,615].
- Ligne de base « toujours alerter » : précision 0,500, rappel 1,000, **F1 0,667** — supérieure au F1
  des agents sur ce petit tirage, ce qui doit être rapporté tel quel.
- `matches.csv` vide (aucun appariement au niveau commentaire dans cette tâche binaire).

Interprétation : sur ce sous-ensemble, les analyseurs statiques prédisent avec une précision modérée
mais un rappel limité, et ne battent pas la ligne de base triviale en F1. Les intervalles sont très
larges avec n = 30 ; aucun appel LLM n'est effectué.

## 4. REF — raffinement de code

Évaluateur : `src/datasets/code_reviewer/evaluate_ref.py` ; moteur : `src/datasets/code_reviewer/refinement.py` ;
script : `scripts/run_codereviewer_ref_eval.py`. Un raffinement valide = statut `ok`, diff non vide,
code modifié et syntaxe vérifiée par Tree-sitter. **Ce n'est pas un taux de résolution de bugs** :
aucun test fonctionnel du programme n'est exécuté.

### 4.1 Baseline déterministe (30 échantillons)

```bash
python scripts/run_codereviewer_ref_eval.py --data workspaces/eval/codereviewer/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref
```

Résultats réels (`reports/eval/codereviewer_ref/`) :

- 30 tentatives, aucune exclusion ; statuts : `no_change` = 30 (comportement sûr attendu sans éditions
  structurées fournies, pas un échec).
- `valid_refinements` = 0, `valid_refinement_rate` = 0,000, `no_change_rate` = 1,000.
- Contrôle syntaxique du code final par l'évaluateur : 30 vérifiés, 28 valides
  (`syntax_valid_rate` = 0,933) — deux fragments de départ contiennent déjà une erreur de syntaxe.
- Comparaison à la référence : 30 comparables, 0 correspondance exacte, similarité moyenne de lignes
  0,986, recouvrement des lignes modifiées 0,000.

### 4.2 Mode LLM borné (3 échantillons, modèle de repli)

Le modèle configuré `gemini-3.8-flash` étant indisponible (504/503), l'exécution a utilisé
`gemini-3.5-flash-lite` par surcharge de la variable de commande, sans modifier `.env`, avec un plafond
de 3 appels :

```bash
LLM_MODEL=gemini-3.5-flash-lite python scripts/run_codereviewer_ref_eval.py \
    --data workspaces/eval/codereviewer/ref_test_subset.jsonl --limit 3 --seed 0 --mode llm \
    --max-llm-calls 3 --output reports/eval/codereviewer_ref_llm
```

Résultats réels (`reports/eval/codereviewer_ref_llm/`) :

| Échantillon | Statut | Détail | Syntaxe finale valide | Similarité lignes |
|---|---|---|---|---|
| 1156 | `invalid_edit` | `search` trouvé 0 fois dans `src/sample_1156.go` | oui | 0,982 |
| 178 | `ok` | 1 édition appliquée sur `src/sample_178.py`, diff non vide | oui | 0,994 |
| 196 | `no_change` | aucune édition retenue | oui | 0,995 |

- 3 tentatives, 3 appels LLM (plafond respecté) ; statuts : `ok` = 1, `no_change` = 1,
  `invalid_edit` = 1.
- `valid_refinement_rate` = 0,333, `no_change_rate` = 0,333, `invalid_edit_rate` = 0,333,
  `llm_error_rate` = 0,000, `budget_exhausted_rate` = 0,000.
- Contrôle syntaxique du code final : 3 vérifiés, 3 valides (`syntax_valid_rate` = 1,000).
- Comparaison à la référence : 3 comparables, 0 exact, similarité moyenne 0,990, recouvrement 0,000.
- Note : dans `results.json`, le champ par échantillon `syntax_checked` reflète le contrôle effectué
  par le moteur après édition (`true` seulement pour l'échantillon `ok`) ; le compteur agrégé
  `syntax_checked` du résumé est le contrôle indépendant de l'évaluateur sur le code final.

## 4.3 Réexécution après extension des règles de sécurité locales

Après passage de 3 à 13 règles locales (voir `docs/VALIDATION_REPORT.md`, section 5.1), les trois
évaluations ont été relancées sur les mêmes sous-ensembles et la même graine 0 :

- MSG : résultats inchangés (30 échantillons, 0 exclusion, 3 constats `size`, TP=0, FP=3, FN=30,
  rappel 0,000) ; l'agent Sécurité reste sans constat sur ces 30 fragments ;
- CLS : résultats inchangés (TP=6, FP=3, FN=9, TN=12 ; F1 0,500 ; MCC 0,218) ;
- REF déterministe : résultats inchangés (30 `no_change`, syntaxe 28/30) ;
- REF LLM borné (3 échantillons, 3 appels sur le modèle `.env` actuel) : résultats inchangés
  (`ok`=1, `no_change`=1, `invalid_edit`=1, `valid_refinement_rate`=0,333).

Ces évaluations ne utilisent pas les packs du registre ; le profil Sécurité étendu y est donc sans
effet mesurable sur ces petits sous-ensembles.

## 4.4 Passage à 200 échantillons par tâche

Pour vérifier le comportement au-delà des petits tirages de 30, les trois évaluations ont été relancées
sur les sous-ensembles `workspaces/eval/codereviewer_200/` (200 échantillons tirés sur 2 000 lignes
scannées en flux par archive, graine 0, archives intactes). Commandes et résultats réels
(2026-12-25) dans `reports/eval/codereviewer_{msg,cls,ref}_200/`.

### 4.4.1 REF déterministe (200 échantillons)

```bash
python scripts/run_codereviewer_ref_eval.py \
    --data workspaces/eval/codereviewer_200/ref_test_subset.jsonl \
    --seed 0 --mode deterministic --output reports/eval/codereviewer_ref_200
```

Résultats réels (`reports/eval/codereviewer_ref_200/`, 2026-12-25) :

- 200 chargés, 200 tentés, aucune exclusion ; statuts : `no_change` = 200 (comportement attendu sans
  éditions structurées fournies).
- `valid_refinements` = 0, `valid_refinement_rate` = 0,000, `no_change_rate` = 1,000.
- Contrôle syntaxique du code final : 200 vérifiés, 188 valides (`syntax_valid_rate` = 0,940) ;
  les 12 fragments invalides le sont déjà dans le code d'origine.
- Comparaison à la référence : 200 comparables, 0 correspondance exacte, similarité moyenne de lignes
  0,987, recouvrement des lignes modifiées 0,000.

### 4.4.2 MSG (200 échantillons)

```bash
python scripts/run_codereviewer_msg_eval.py \
    --data workspaces/eval/codereviewer_200/msg_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_msg_200
```

Résultats réels (`reports/eval/codereviewer_msg_200/`, 2026-12-25) :

- 200 échantillons chargés, 200 utilisables, 200 avec commentaire de référence, aucune exclusion,
  aucune erreur d'agent ; 10 reconstructions approximatives (`oldf` absent).
- 200 commentaires de référence, **73 constats prédits** (56 `size`, 17 `complexity`), **0 paire
  appariée** ; 69 lignes candidates dans `matches.csv` rejetées explicitement
  (`similarity_too_low_for_unknown_category` 44, `category_mismatch` 24, `similarity_too_low` 1).
- TP = 0, FP = 73, FN = 200 ; rappel global = 0,000 (IC95 [0,000 ; 0,000]) ; rappel « adressable »
  (n = 16) = 0,000 ; précision (borne inférieure) = 0,000 ; F1 = 0,000.
- Les 5 commentaires de référence de catégorie `security` n'ont reçu aucun constat de l'agent
  Sécurité sur ce tirage ; les 73 constats prédits sont de l'agent Dette technique.
- Interprétation : le rappel nul se confirme à 200 échantillons ; la précision reste une borne
  inférieure (un constat non apparié peut être un vrai problème non commenté) et la similarité
  lexicale ne mesure pas la sémantique. Ce n'est toujours pas un score sur le dataset complet.

### 4.4.3 CLS (200 échantillons)

```bash
python scripts/run_codereviewer_cls_eval.py \
    --data workspaces/eval/codereviewer_200/cls_test_subset.jsonl \
    --seed 0 --agents technical_debt,security --bootstrap 300 \
    --output reports/eval/codereviewer_cls_200
```

Résultats réels (`reports/eval/codereviewer_cls_200/`, 2026-12-25) :

- 200 échantillons chargés et évalués, 0 exclusion, 0 erreur d'agent, 0 label manquant.
- Prévalence = 0,520 (104 hunks positifs / 96 négatifs) ; taux d'alerte = 0,180.
- Matrice de confusion : **TP = 16, FP = 20, FN = 88, TN = 76**.
- Exactitude 0,460 ; précision 0,444 ; rappel 0,154 ; F1 0,229 ; MCC −0,071.
- IC95 bootstrap (300 rééchantillonnages, graine 0) : exactitude [0,395 ; 0,545], précision
  [0,300 ; 0,625], rappel [0,091 ; 0,219], F1 [0,143 ; 0,314], MCC [−0,199 ; 0,075], taux d'alerte
  [0,130 ; 0,230], prévalence [0,440 ; 0,590].
- Ligne de base « toujours alerter » : précision 0,520, rappel 1,000, **F1 0,684** (IC95
  [0,611 ; 0,742]) — très supérieure au F1 des agents sur ce tirage.
- `matches.csv` vide (aucun appariement au niveau commentaire dans cette tâche binaire).

Interprétation : à 200 échantillons, les analyseurs statiques (déclenchement sur constat actif de
gravité ≥ `MEDIUM`) prédisent avec une précision proche du hasard (0,444 pour une prévalence 0,520)
et un rappel faible (0,154) ; le MCC est négatif (−0,071). Les agents détectent une minorité de hunks
commentés par des humains, qui relèvent souvent de critères hors de leur portée (nommage, logique,
style). Ce résultat ne mesure que `technical_debt` + `security` sans LLM et ne doit pas être lu comme
un score sur le dataset complet.

## 5. Limites méthodologiques (communes et spécifiques)

- **Taille** : sous-ensembles locaux de 30 et 200 échantillons par tâche (3 pour REF LLM) : indicateurs, pas classement ; le dataset complet n'est pas évalué.
- **MSG** : localisation au hunk (CodeReviewer ne donne pas de ligne) ; vérité partielle ; catégories
  inférées par règles lexicales ; similarité TF-IDF lexicale, pas sémantique ; agent Dépendances non
  évalué (un seul fichier par échantillon) ; reconstruction approximative sans `oldf`.
- **CLS** : label binaire `y` = « le hunk mérite un commentaire », pas une vérité de qualité ; la
  prédiction dépend du seuil de gravité ; erreurs d'agent exclues ; IC larges ; non comparable à un
  relecteur humain ou génératif.
- **REF** : une édition valide et syntaxiquement correcte n'est pas une correction fonctionnelle ;
  aucun test n'est exécuté ; la référence est une solution parmi d'autres ; mode déterministe sans
  éditions fournies = `no_change` attendu.
- **LLM** : MSG et CLS n'utilisent aucun LLM ; REF LLM utilise un modèle de repli borné à 3 appels ;
  les résultats ne concernent pas le modèle configuré initialement indisponible.

## 6. Reproduction

Les commandes ci-dessus sont celles exécutées ; les sorties sont dans `reports/eval/codereviewer_*`
(non versionnés). Pour le passage à 200 échantillons, les commandes sont celles de la section 4.4
(sous-ensembles `workspaces/eval/codereviewer_200/` et sorties `reports/eval/codereviewer_*_200/`). Les tests associés sont `tests/datasets/test_codereviewer_evaluators.py` et
`tests/datasets/test_refinement_engine.py`.

## 7. Compléments 19–21 — schéma courant et preuves réelles (2026-12-25)

Cette section décrit l'état courant des évaluateurs après les compléments 19 à 21. Les sous-ensembles
et archives restent inchangés ; les valeurs ci-dessous sont relues dans les `results.json` persistés.

### 7.1 CLS — classe positive, prédiction, ablations et sous-groupes

- **Définition réelle de la classe positive** (`meta.definitions.positive_class`) : `y=1` / `label=1`
  correspond à un hunk associé à au moins un commentaire de revue humain (`msg` non vide). Contrôle
  sur `cls-test.jsonl` : 31 252 enregistrements, 15 626 `y=1` avec `msg` non vide et 15 626 `y=0`
  avec `msg` vide. Ce n'est **pas** une vérité de bug, de sécurité ou de régression architecturale.
- **Conversion constat → prédiction** : un hunk est prédit positif si au moins un constat actif
  (`MODIFIED`/`NEW`) a une gravité ≥ `MEDIUM` ; sinon négatif. Un échantillon non normalisable ou une
  erreur d'agent est exclu, jamais forcé à un négatif.
- **Métriques (30 échantillons, `reports/eval/codereviewer_cls/results.json`)** : TP 6, FP 3, FN 9,
  TN 12 ; exactitude 0,600, précision 0,667, rappel 0,400, F1 0,500, MCC 0,218, balanced accuracy
  0,600, prévalence 0,500, taux d'alerte 0,300. Par classe : positive support 15, précision 0,667,
  rappel 0,400, F1 0,500 ; négative support 15, précision 0,571, rappel 0,800, F1 0,667.
- **Baselines** : toujours-positif F1 0,667 (précision 0,500, rappel 1,000), toujours-négatif F1
  `None` (précision indéfinie), classe majoritaire identique à toujours-positif. La baseline triviale
  dépasse le F1 des agents sur ce tirage ; à 200 échantillons la baseline toujours-positif atteint
  F1 0,684 contre 0,229.
- **Ablations individuelles réellement exécutées** (`ablations.executed=true`, conditions persistées) :
  chaque ablation relance le workflow complet sur les 30 échantillons avec les agents restants, sans
  suppression post-hoc de constats.
  - Retrait de `technical_debt` (agents actifs `security`) : TP 0, FP 0, FN 15, TN 15 ; précision et
    F1 `None` (aucun positif prédit), rappel 0,000 ; 0 appel LLM.
  - Retrait de `security` (agents actifs `technical_debt`) : TP 6, FP 3, FN 9, TN 12 ; précision
    0,667, rappel 0,400, F1 0,500 ; 0 appel LLM.
  - Budget LLM identique (aucun appel) ; les agents évalués sont déterministes.
- **Sous-groupes** : `language` (8 langages, n ≤ 9, tous `sufficient_data=false`), `project`
  (28 projets, n ≤ 2, tous insuffisants), `reconstruction` (`exacte` n=27 F1 0,571 ; `approximative`
  n=3, 0 TP). Aucun sous-groupe langage/projet n'a assez de données pour une conclusion propre.
- **Bootstrap** : percentile, 300 rééchantillonnages, unité = hunk/sample normalisé, niveau 95 %,
  graine 0 ; IC F1 [0,200 ; 0,696], MCC [−0,134 ; 0,528], précision [0,308 ; 0,917], rappel
  [0,143 ; 0,615]. Aucune différence n'est déclarée significative sans analyse dédiée.
- **Déséquilibre** : l'accuracy seule est trompeuse ; lire support, par-classe, balanced accuracy,
  MCC et baselines. Les agents déterministes sans LLM ne sont pas comparables à un relecteur humain
  ou à un modèle génératif (budget LLM 0 contre des méthodes génératives).
- **Ancien rapport 200** : `reports/eval/codereviewer_cls_200/results.json` conserve l'ancien schéma
  (sans ablations, ni sous-groupes, ni définitions de classe positive) ; l'interface Flask l'affiche
  en lecture partielle sans recalculer les métriques.

### 7.2 MSG — matching configurable, diagnostics et statistiques par agent

- **Stratégie** (`meta.matching_strategy`, `meta.match_config`, seuils déclarés avant évaluation) :
  critères examinés séparément `file`, `line_overlap`, `category`, `semantic_similarity`,
  `technical_relevance`, `competent_agent` ; appariement un-pour-un glouton déterministe par score
  décroissant, paires évincées marquées ambiguës, option many-to-many désactivée par défaut
  (`allow_many_to_many=false`). Seuils : `min_similarity=0.15`, catégorie inconnue 0.35, catégorie
  croisée 0.60, tolérance de ligne 0, fichier/ligne/pertinence/compétence requis, statuts actifs
  `MODIFIED`/`NEW`. Scorer par défaut TF-IDF lexical (`TfidfScorer`) ; juge LLM possible par injection.
- **Aucune attribution inventée** : la compétence porte sur l'agent émetteur et la catégorie de son
  constat ; aucun commentaire de référence n'est attribué arbitrairement à un agent.
- **Rejeu réel** (`--from-results`, aucun nouvel appel LLM ni réexécution d'agent) :
  - 30 échantillons : 30 références, 3 constats, 3 `association_records`, 0 paire candidate, 0
    appariée, 3 rejetées (`category_mismatch:1`, `similarity_too_low:1`,
    `similarity_too_low_for_unknown_category:1`), 0 ambiguë. Références adressables 1, non
    adressables 29. Décisions finales : 3 `rejected`. Nécessite 0 association retenue.
  - 200 échantillons : 200 références, 73 constats, 73 `association_records`, 0 paire candidate, 0
    appariée, 73 rejetées (`category_mismatch:24`, `location_mismatch:4`, `similarity_too_low:1`,
    `similarity_too_low_for_unknown_category:44`), 0 ambiguë. Références adressables 16, non
    adressables 184. Décisions finales : 73 `rejected`.
- **Par agent** (`comment_level_by_agent`, persisté dans `results.json` et affiché par Flask) :
  `technical_debt` 3 constats / 30 refs (200 : 73 / 200), 0 TP, 0 rappel global et adressable,
  précision borne basse 0,000, FN adressables 1 (200 : 16) ; `security` 0 constat, précision `None`
  (dénominateur nul), rappel 0,000. Échantillons non évaluables pour l'agent : 0.
- **Enregistrements par association** : chaque constat produit un enregistrement dans
  `samples[].decisions` / `matching_diagnostics` avec identifiants constat/référence, score de
  similarité, preuves, critères satisfaits/non satisfaits, décision finale et justification ; les
  rejets sont conservés avec leur motif. Les compteurs distinguent non adressables, adressables,
  faux positifs (borne basse), faux négatifs adressables, ambiguës et non évaluables.
- **Interprétation** : 0 appariement ne prouve pas l'absence de problème ; la précision est une borne
  inférieure et un commentaire hors compétence des agents ne peut pas être retrouvé. Limite :
  similarité lexicale par défaut, vérité partielle, sous-ensemble local.

### 7.3 REF — isolation, dimensions séparées et absence de tests fonctionnels

- **Moteur isolé** (`src/datasets/code_reviewer/ref_isolation.py`) : `GenerationRequest` n'expose que
  les champs autorisés (code initial, fichiers, chemin, commentaire, langage, constat,
  recommandation, contexte, mode, éditions) ; `target_code` et `reference_diff` restent dans
  `EvaluationReference`, lu par l'évaluateur uniquement après le moteur. Test dédié :
  `GenerationRequest` et le prompt/arguments LLM ne contiennent jamais la référence.
- **Application contrôlée** : copie de travail, préservation de l'original, refus des chemins hors
  workspace et des éditions ambiguës (motif absent ou multiple), contrôle de syntaxe Tree-sitter,
  diff unifié traçable. Vérifié par `tests/datasets/test_refinement_engine.py`.
- **Dimensions séparées** (`evaluation_dimensions`, `syntactic_validity`, `reference_comparison`,
  `functional_tests`) :
  - 30 échantillons (`reports/eval/codereviewer_ref/results.json`) : 30 tentatives, 30 `no_change`,
    0 raffinement valide ; syntaxe vérifiée 30, valide 28 (0,9333) ; référence comparable 30, exact 0,
    similarité moyenne de lignes 0,985966, recouvrement des lignes modifiées 0,000.
  - 200 échantillons (`reports/eval/codereviewer_ref_200/results.json`) : 200 `no_change`, 0 valide ;
    syntaxe 188/200 (0,9400) ; exact 0, similarité moyenne 0,986575.
  - **Tests fonctionnels** : `functional_tests.available=false`, `executed=0`, `success_rate=null` ;
    aucun test n'est exécuté ni revendiqué. Similarité élevée à la référence ≠ correction
    fonctionnelle. Le mode déterministe sans éditions fournies produit `no_change` par conception.
- **Ancien rapport REF LLM** (`reports/eval/codereviewer_ref_llm/results.json`, 3 échantillons) :
  ancien schéma, affiché partiellement par Flask ; il n'est pas recalculé ni fusionné avec les
  rapports déterministes.
