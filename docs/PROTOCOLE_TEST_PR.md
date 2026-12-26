# Protocole de test sur de vraies PR (vérité connue)

Objectif : mesurer le système sur de **vraies PR GitHub** dont on connaît à l'avance le résultat, en
protégeant le quota gratuit de Gemini. Le dépôt de démonstration est généré par
`scripts/make_demo_pr_repo.py` ; les résultats attendus ci-dessous ont été obtenus en rejouant ces
scénarios dans le vrai workflow (vrais agents, vrai Semgrep avec `config/semgrep/local_rules.yaml`,
GitHub simulé depuis un dépôt local, LLM hors ligne) et sont figés dans
`tests/integration/test_demo_pr_expected_results.py`.

## Les 5 PR unitaires et la PR F complète

| PR | Branche | Contenu | Résultat attendu |
|---|---|---|---|
| 1 | `pr-a-vuln-complexity` | `shop/export.py` : `subprocess.call(..., shell=True)`, `eval()`, fonction `classify` à 13 branches | Sécurité : 2 × **NEW** (shell, eval). Dette : 1 × **NEW** complexité `classify` |
| 2 | `pr-b-clean-refactor` | en-tête ajouté à `pricing.py` (décale les lignes) + petite fonction propre | **Aucun NEW**. Dette : `legacy_discount` reste **EXISTING** |
| 3 | `pr-c-rename` | `utils.py` renommé en `helpers.py`, contenu identique | Sécurité : `shell=True` **EXISTING** (ni NEW ni FIXED) |
| 4 | `pr-d-cycle` | `orders.py` ↔ `inventory.py` s'importent mutuellement | Dépendances : 1 × **NEW** `circular_dependency` |
| 5 | `pr-e-fix` | `shell=True` remplacé par `shlex.split` | Sécurité : 1 × **FIXED** |
| 6 | `pr-f-all-agents` | cumule A + B + D + E et touche `shop/legacy.py` (contenant un `eval()` préexistant) | Sécurité : 2 NEW (shell, eval), 1 FIXED (shell `utils.py`), 1 EXISTING (eval `legacy.py`) ; Dette : 1 NEW (`classify`), 1 EXISTING (`legacy_discount`) ; Dépendances : 1 NEW `circular_dependency` |

Chaque PR contient aussi un piège que les versions ratées : PR 2 et 3 vérifient l'absence
de faux NEW/FIXED (décalage de lignes, renommage), PR 1 vérifie qu'une seconde faille n'est pas masquée.
La **PR F** est le scénario recommandé pour une validation LLM unique de bout en bout : elle sollicite
les 3 agents, avec les statuts NEW, FIXED et EXISTING, et impose au moins 4 appels LLM (dépendances,
dette, sécurité, synthèse).

Avec les règles du **registre** (`p/security-audit`, `p/secrets`, `p/python`) : mêmes statuts attendus,
mais les gravités et le nombre d'alertes peuvent différer (d'après votre contrôle : `shell=True` HIGH,
`eval` MEDIUM) et des alertes supplémentaires de faible gravité sont possibles. Ce cas n'a pas pu être
rejoué par moi (semgrep.dev inaccessible) : traitez la liste ci-dessus comme un minimum à retrouver.

## Mise en place

```powershell
# 1. Générer le dépôt local (dossier inexistant ou vide)
python scripts/make_demo_pr_repo.py --output D:\Data\demo-review-repo

# 2. Créer sur GitHub un dépôt VIDE (sans README), par ex. demo-review-repo, puis :
cd D:\Data\demo-review-repo
git remote add origin https://github.com/VOTRE_COMPTE/demo-review-repo.git
git push -u origin main
git push origin pr-a-vuln-complexity pr-b-clean-refactor pr-c-rename pr-d-cycle pr-e-fix pr-f-all-agents
```
Ouvrez ensuite **5 PR unitaires vers `main`, dans l'ordre A, B, C, D, E** (elles porteront les numéros 1 à 5),
puis la PR F (numéro 6), via GitHub (« Compare & pull request ») ou `gh pr create --base main --head <branche> --title ... --body ...`.
Pour tester uniquement le scénario complet dans un dépôt neuf, poussez seulement `main` et
`pr-f-all-agents`, ouvrez une seule PR (elle portera le numéro 1) et utilisez l'option `--demo-pr 6`
du vérificateur : cet entier désigne le **scénario de vérité terrain**, pas le numéro GitHub.
Pour un dépôt privé, votre `GITHUB_TOKEN` doit pouvoir lire le dépôt et ses PR.

## Passe 1 — sans LLM (0 appel, 0 quota)

```powershell
# Facultatif : reproduire exactement le tableau (règles locales). Sans cette ligne : règles du registre.
$env:SEMGREP_CONFIGS = "config/semgrep/local_rules.yaml"

1..5 | ForEach-Object { python -m scripts.run_full_review --pr https://github.com/VOTRE_COMPTE/demo-review-repo/pull/$_ --no-llm --output reports/demo/pr$_ }
```
Lecture des constats d'une PR (`Show-Pr 1`) :
```powershell
function Show-Pr($n) {
  foreach ($a in "dependency","debt","security") {
    $f = Get-ChildItem "reports\demo\pr$n\${a}_*.json"
    $j = Get-Content $f -Raw -Encoding UTF8 | ConvertFrom-Json
    $items = if ($a -eq "dependency") { $j.result.findings } else { $j.findings }
    "== PR $n / $a"; $items | Format-Table status, severity, category, file, title -AutoSize
  }
}
Show-Pr 1
```
En mode `--no-llm`, la couverture est **partielle par construction** et la décision vaut au moins
`human_review_required` : c'est voulu (aucune interprétation LLM). Seuls les constats comptent ici.

## Passe 2 — avec LLM, quota maîtrisé

Une revue coûte **au minimum 4 appels** (1 dépendances + ≥ 1 dette + ≥ 1 sécurité + 1 synthèse) ; la valeur
réelle s'affiche en fin d'exécution (`Appels LLM utilisés`) et dans `llm_calls` des rapports.
Les constats préexistants ne sont pas envoyés au LLM (`LLM_EXPLAIN_EXISTING=false`), ce qui évite les lots inutiles.

```powershell
Remove-Item Env:SEMGREP_CONFIGS -ErrorAction SilentlyContinue   # règles du registre
python -m scripts.run_full_review --pr https://github.com/VOTRE_COMPTE/demo-review-repo/pull/1 --max-llm-calls 8 --output reports/demo_llm/pr1
Start-Sleep -Seconds 60
python -m scripts.run_full_review --pr https://github.com/VOTRE_COMPTE/demo-review-repo/pull/2 --max-llm-calls 8 --output reports/demo_llm/pr2
```
Conseils quota (offre gratuite) :
- Commencez par les PR **1 puis 2** seulement ; ajoutez 5, 4 et 3 les jours suivants si besoin.
- Attendez environ une minute entre deux revues (limites par minute) ; vérifiez les limites réelles de votre
  modèle dans Google AI Studio (elles changent).
- `--max-llm-calls N` plafonne la revue. En cas de dépassement de quota (erreur 429), l'agent concerné est
  **dégradé** (`degraded_agents` non vide) : ses constats sont conservés, relancez plus tard.

Attendu avec LLM : PR 1 → décision `human_review_required` ou `changes_required` (jamais `acceptable`) et les
3 constats dans `correlated_findings` (garanti par le code) ; PR 2 et 3 → aucun constat NEW, décision
`acceptable` attendue ; PR 4 → le cycle apparaît dans `correlated_findings` ; PR 5 → la faille corrigée est
signalée comme corrigée. La rédaction exacte reste celle de Gemini ; seuls les faits ci-dessus sont garantis.

### Validation LLM unique avec la PR F (recommandée)

```powershell
python -m scripts.run_full_review --pr https://github.com/VOTRE_COMPTE/demo-review-repo/pull/1 --max-llm-calls 8 --output reports/demo_llm/prf
python scripts/check_review_report.py --dir reports/demo_llm/prf --mode llm --demo-pr 6
```
Attendu : 3 agents `completed`, 0 agent dégradé, `llm_calls` ≥ 4, décision non `acceptable` (2 NEW HIGH
en sécurité), les 7 constats de la PR F retrouvés, et le contrôle 19/0/0 (plus les lignes `D-*` de vérité
terrain). Le nombre exact d'appels dépend du découpage en lots de Gemini ; `--max-llm-calls 8` couvre le
scénario.

## Contrôle automatique des rapports
```powershell
1..5 | ForEach-Object { python scripts/check_review_report.py --dir reports/demo/pr$_ --mode offline --demo-pr $_ }
python scripts/check_review_report.py --dir reports/demo_llm/pr1 --mode llm --demo-pr 1
python scripts/check_review_report.py --dir reports/demo_llm/prf --mode llm --demo-pr 6
```
Le mode `llm` vérifie en plus que chaque constat est expliqué, que chaque constat NEW/MODIFIED a une
recommandation, que la synthèse contient résumé, recommandations, impact par constat, et que la couverture est
complète. Détail des critères : `docs/RECETTE_COMPLETE.md`.

## Grille de mesure
Pour chaque PR, comparez attendu / obtenu : détections attendues = 3 (PR1) + 1 (PR4) + 1 FIXED (PR5) = **5** ;
faux NEW attendus = **0** sur PR 2 et 3. Rappel = détections retrouvées / 5 ; fausses alarmes = NEW inattendus.
Notez aussi `analysis_errors` (vide attendu), `degraded_agents` et `llm_calls`.
