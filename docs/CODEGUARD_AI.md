# CodeGuard AI — application web finale (React + API Flask)

Date de validation : 2026-12-25.

CodeGuard AI transforme le moteur multi-agents et les rapports persistés existants en une
application web lisible par un utilisateur final. Le projet a été **fait évoluer sans réécriture** :
moteur, agents, analyseurs, prompts, règles Semgrep, workflow LangGraph, comparaison BASE/HEAD,
évaluations CodeReviewer/SWE-bench, configurations Docker et interface Flask historique sont
conservés. Aucun résultat n'est simulé : l'interface lit `reports/` et l'état réel des jobs.

## 1. Architecture finale

```
frontend/ (React 18 + Vite + React Router + Tailwind + Axios + i18next + Lucide)
   │  services/api.js (REST /api, erreurs normalisées, téléchargements)
   ▼
src/ui/api.py (routes REST, validation stricte, CORS, erreurs JSON)
   ├─ src/ui/presentation.py (DTO de présentation en lecture seule, fr/en/ar)
   ├─ src/ui/messages.py (textes localisés fr/en/ar)
   ├─ src/ui/pdf.py (PDF ReportLab à la demande, sans modifier les originaux)
   ├─ src/ui/notifications.py (SMTP env-only, envoi unique isolé)
   └─ src/ui/jobs.py (jobs asynchrones existants + étape datasets + notification)
          ▼
   moteur existant : agents, analyseurs déterministes, rapports JSON persistés, benchmarks
```

Principes respectés :

- **DTO de présentation** : `presentation.py` lit les rapports réels (schémas actuel et ancien)
  sans recalculer les métriques ni modifier les fichiers. Les statuts absents, indisponibles,
  partiels ou en erreur sont distingués ; une gravité ou un périmètre inconnu reste `unknown` et
  rend le DTO `partial` au lieu d'être inventé.
- **Progression honnête** : les 6 étapes (récupération du code, dépendances, qualité, sécurité,
  rapport final, email) proviennent de l'état réel du job et des rapports. Une étape en attente
  n'est jamais affichée comme terminée.
- **Sévérités** : `CRITICAL/HIGH → Critique`, `MEDIUM → Important`, `LOW/INFO → Remarque`,
  inconnu → « Non classé ». Le badge « Bon » n'est affiché que si l'analyse est terminée,
  non partielle, sans problème actif et avec des données suffisantes.
- **Multilingue** : français par défaut, anglais, arabe avec `dir="rtl"` automatique et propriétés
  logiques Tailwind (`ms/me/ps/pe/border-s/e`, `rtl:`). La langue est mémorisée dans
  `localStorage` (`codeguard_lang`) et propagée à l'API, aux PDF et aux emails. Les chemins,
  extraits de code, identifiants et noms techniques restent LTR et fidèles (classe `.tech`).
  Les textes persistés des agents ne sont pas traduits automatiquement : l'original est conservé
  avec une mention explicite ; recommandations et explications génériques sont localisées quand
  la structure le permet, sinon la recommandation originale reste affichée.
- **Email** : désactivé par défaut, activé au lancement avec validation d'adresse. Envoi
  uniquement après la fin réelle du job, un seul envoi atomique par événement, échec SMTP isolé
  qui ne fait pas échouer la revue. Sujet français exact : « Votre analyse CodeGuard AI est terminée. ».
  Aucun identifiant ou mot de passe SMTP n'est journalisé ni renvoyé par l'API.
- **Sécurité** : validation stricte des identifiants, slugs, workspaces, types de rapports,
  langues et emails ; téléchargements limités aux rapports connus du job et contrôlés sous
  `reports_dir` ; erreurs internes masquées ; JSON/ZIP/PDF assainis ; `Cache-Control: no-store`
  sur l'API ; CORS limité aux origines configurées. Les téléchargements ne modifient jamais les
  JSON originaux.
- **Benchmarks** : section secondaire « Évaluation du système », en lecture seule, CodeReviewer
  et SWE-bench séparés, sans score global combiné, avec limites scientifiques et données brutes.

## 2. Pages et composants

| Page | Route | Contenu |
| --- | --- | --- |
| Vue d'ensemble | `/` | Dernière analyse, état global, compteurs critique/important/remarque, recommandation, 3 cartes de domaine, lien évaluation ; aucun score artificiel. |
| Nouvelle analyse | `/new-review` | URL PR, workspace facultatif, budget LLM, désactivation LLM, datasets, notification décochée + email validé ; suivi réel via `?review=<id>`. |
| Problèmes détectés | `/issues` | Regroupement Critique/Important/Remarque/Non classé, onglets actifs/autres constats, filtres gravité et domaine, cartes avec explication, conséquence, recommandation, agent, analyseur et « Voir les détails ». |
| Rapports | `/reports` | 4 sections (Sécurité, Qualité et dette technique, Dépendances et architecture, Synthèse finale), PDF par section et global, JSON, ZIP, détails techniques repliables (commits BASE/HEAD, métriques, extraits, JSON brut). |
| Historique | `/history` | Projets/PR persistés, recherche projet/PR, compteurs, consultation et téléchargement PDF sans recalcul. |
| Paramètres | `/settings` | Langue (FR/EN/AR), préférences email locales, informations application/backend, fonctionnalités, limites, lien vers l'interface Flask historique. |
| Évaluation du système | `/evaluation` | Benchmarks persistés CodeReviewer (CLS/MSG/REF) et SWE-bench (diagnosis/resolution/static), détail par rapport, échantillons et limites. |

## 3. Fichiers créés

### Backend

- `src/ui/api.py` — API REST, validation, erreurs JSON, téléchargements assainis, CORS.
- `src/ui/messages.py` — textes localisés fr/en/ar et helpers de langue.
- `src/ui/notifications.py` — validation email, configuration SMTP env-only, envoi unique isolé.
- `src/ui/pdf.py` — génération PDF ReportLab localisée (fr/en/ar, arabe façonné et RTL).
- `src/ui/presentation.py` — DTO de présentation en lecture seule (dashboard, détail, statut,
  historique, étapes, notifications, datasets, benchmarks).
- `tests/ui/test_codeguard_api.py` — 45 tests backend CodeGuard (API, DTO, PDF, emails, sécurité,
  localisation, benchmarks, non-régression interface historique).

### Frontend (`frontend/`)

- Racine : `package.json`, `package-lock.json`, `vite.config.js`, `tailwind.config.js`,
  `postcss.config.js`, `index.html`, `.gitignore`, `.env.example`.
- Entrée : `src/main.jsx`, `src/App.jsx`.
- Services et utilitaires : `src/services/api.js`, `src/hooks/useLanguage.js`,
  `src/hooks/usePageTitle.js`, `src/utils/format.js`, `src/utils/validation.js`,
  `src/utils/preferences.js`, `src/styles/index.css`.
- i18n : `src/i18n/index.js`, `src/i18n/locales/fr.json`, `src/i18n/locales/en.json`,
  `src/i18n/locales/ar.json`.
- Composants : `src/components/common/{SeverityBadge,StatusBadge,LoadingState,ErrorBanner,EmptyState,PageHeader}.jsx`,
  `src/components/layout/{Sidebar,Header,AppLayout}.jsx`,
  `src/components/language/LanguageSwitcher.jsx`,
  `src/components/dashboard/{CategoryCard,CountsStrip}.jsx`,
  `src/components/notifications/{NotificationSection,NotificationStatus}.jsx`,
  `src/components/review/StageProgress.jsx`,
  `src/components/issues/{IssueFilters,IssueCard}.jsx`,
  `src/components/reports/{ReportSection,TechnicalDetails}.jsx`.
- Pages : `src/pages/{DashboardPage,NewReviewPage,IssuesPage,ReportsPage,HistoryPage,SettingsPage,EvaluationPage}.jsx`.
- Tests : `src/test/{setup.js,helpers.jsx,fixtures.js,i18n.test.jsx,components.test.jsx,pages.test.jsx,pages-secondary.test.jsx,api.test.js}`.

### Documentation

- `docs/CODEGUARD_AI.md` (ce document), `frontend/.env.example`.

## 4. Fichiers modifiés

- `src/ui/app.py` — injection notifier, CORS, en-têtes de sécurité, gestion d'erreurs JSON `/api/`,
  enregistrement de l'API, conservation des routes Flask historiques et benchmarks.
- `src/ui/jobs.py` — notification après fin réelle, étape datasets, tâches datasets assainies,
  reprise des jobs interrompus conservée.
- `config/settings.py` — `app_base_url`, `cors_allowed_origins`, variables SMTP optionnelles.
- `requirements.txt`, `pyproject.toml` — `Flask-Cors`, `reportlab`, `arabic-reshaper`,
  `python-bidi`, `pillow`.
- `.env.example` — section CodeGuard AI documentée, sans secret réel.
- `README.md` — section CodeGuard AI et lien vers ce document.
- `frontend/src/test/setup.js` — configuration Vitest/RTL (nettoyage, langue par défaut).

Les prompts, algorithmes d'agents, règles Semgrep, workflow LangGraph, évaluations de datasets,
fichiers `.env` réels et archives de datasets n'ont pas été modifiés.

## 5. Routes API

Préfixe `/api` ; erreurs JSON `{ "error": { "code", "message", "details"? } }` ; langue via
`lang`/`language` ou `Accept-Language` (`fr` par défaut).

| Méthode | Route | Rôle |
| --- | --- | --- |
| GET | `/api/config` | Langues, budget LLM par défaut/limite, fonctionnalités disponibles. |
| POST | `/api/reviews` | Lance une analyse asynchrone (202) ; 409 si analyse active sur la même PR. |
| GET | `/api/reviews` | Historique paginé/filtré (`q`), sans recalcul. |
| GET | `/api/reviews/<job_id>` | Détail complet DTO (résumé, problèmes, 4 rapports, étapes, téléchargements). |
| GET | `/api/reviews/<job_id>/status` | Statut réel, avancement, étapes, notification, datasets. |
| GET | `/api/reviews/<job_id>/reports` | Liste des 4 rapports de présentation. |
| GET | `/api/reviews/<job_id>/reports/<report_type>` | Rapport de présentation (`security`, `debt`, `dependency`, `synthesis`). |
| GET | `/api/reviews/<job_id>/reports/<report_type>/pdf` | PDF localisé (`type` ou `full`, `lang`, `inline=1`). |
| GET | `/api/reviews/<job_id>/download` | ZIP des JSON assainis, ou JSON unique avec `?type=...`. |
| GET | `/api/benchmarks` | Vue d'ensemble en lecture seule des rapports d'évaluation persistés. |
| GET | `/api/benchmarks/<task>` | Vue d'une tâche (`cls`, `msg`, `ref`, `swebench`). |
| GET | `/api/benchmarks/<task>/<report_id>` | Détail d'un rapport persisté (sans recalcul). |
| GET | `/api/benchmarks/<task>/<report_id>/instance/<index>` | Instance/échantillon brut. |

Routes Flask historiques (`/`, formulaires, rapports HTML, téléchargements existants, pages
benchmarks) conservées et fonctionnelles.

## 6. Installation et lancement

### Prérequis

- Python 3.12 avec le venv du projet déjà installé ; dépendances backend :
  `.venv/Scripts/python.exe -m pip install -r requirements.txt`.
- Node.js 20+ / npm (validé avec Node 20.20.2, npm 10.8.2).

### Backend Flask (API + interface historique)

```bash
cd D:/M1_AI/M2_Master/AI_Agentic/code-review-multi-agent-improved/code-review-multi-agent-improved
.venv/Scripts/python.exe scripts/run_ui.py --host 127.0.0.1 --port 5000
# API : http://127.0.0.1:5000/api/config
# Interface historique : http://127.0.0.1:5000/
```

### Frontend React

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173, proxy /api -> http://127.0.0.1:5000
npm run build        # bundle de production dans frontend/dist
npm run preview      # prévisualisation du build
npm test             # Vitest (61 tests)
```

Variables frontend facultatives (voir `frontend/.env.example`) : `VITE_API_PROXY_TARGET`
(défaut `http://127.0.0.1:5000`), `VITE_API_BASE_URL` (défaut `/api`), `VITE_LEGACY_URL`
(défaut `http://127.0.0.1:5000/`).

## 7. Variables d'environnement et SMTP

Backend (voir `.env.example`, sans valeurs réelles) : `APP_BASE_URL`,
`CORS_ALLOWED_ORIGINS`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
`SMTP_FROM`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `SMTP_TIMEOUT_SECONDS`, plus les réglages
existants (`REPORTS_DIR`, `MAX_LLM_CALLS_PER_ANALYSIS`, `DATASET_PIPELINE_ENABLED`, etc.).

- Sans `SMTP_HOST`/`SMTP_FROM` configurés, la fonctionnalité email est signalée indisponible :
  l'analyse se déroule normalement, l'envoi demandé est marqué en échec isolé, sans bloquer la revue.
- Pour activer les emails, renseigner les variables SMTP dans le `.env` local uniquement, puis
  redémarrer Flask. Ne jamais committer `.env` ni de mot de passe réel.

## 8. Génération PDF

Les PDF sont générés à la demande par ReportLab en mémoire (`BytesIO`) à partir du DTO de
présentation et des rapports persistés, dans la langue demandée ; aucun fichier original n'est
modifié. Les chemins PDF sont exposés dans les pages Rapports/Historique et par
`GET /api/reviews/<id>/reports/<section>/pdf?lang=fr|en|ar` (section `full` pour le rapport complet).

- Polices Unicode système détectées automatiquement (DejaVu/Noto sous Linux ; par défaut sous
  Windows) ; surcharge possible via `CODEGUARD_PDF_FONT` et `CODEGUARD_PDF_FONT_BOLD`.
- Arabe : façonnage `arabic-reshaper` + `python-bidi` pour les libellés ; valeurs techniques
  (chemins, code, identifiants) conservent leur sens LTR.
- Si ReportLab est absent, l'API renvoie une erreur explicite `pdf_unavailable` sans casser le reste.

## 9. Validation exécutée (2026-12-25)

### Backend

- Référence avant modifications CodeGuard : `503 passed in 226.93s` (tous les tests existants).
- Après modifications : `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q`
  → **`548 passed in 216.12s (0:03:36)`** (503 tests existants préservés + 45 nouveaux).
- `python -m ruff check src config tests` → `All checks passed!`.
- `python -m compileall -q src config tests` → code de sortie 0.
- Les tests backend vérifient notamment : DTO sans mutation, gravités/périmètres inconnus non
  inventés, étapes en attente non terminées, validations d'erreurs, 409, téléchargements
  assainis (secrets masqués), PDF dans les 15 combinaisons langue × section, emails localisés
  et envoi unique isolé, benchmarks en lecture seule, CORS et non-régression Flask.

### Frontend

- `npm test` → **5 fichiers de tests, 61 tests réussis** (i18n/RTL, composants, six pages,
  historique/paramètres/évaluation, service API/validation/préférences).
- `npm run build` → 1695 modules transformés, JS 499,35 kB (gzip 144,57 kB), CSS 40,39 kB
  (gzip 7,12 kB), build réussi.

### Vérification réelle en navigateur et API

Flask (`127.0.0.1:5000`) et Vite (`127.0.0.1:5173`) lancés temporairement puis arrêtés après test.
Analyse réelle persistée utilisée : `algodelinux_cubic_1-fd895a64` (PR Cubic #1).

- Vue d'ensemble : projet, date, « Attention requise », 5 critiques / 5 importants / 0 remarque,
  recommandation, 3 domaines et liens réels.
- Problèmes : 10 constats actifs (5 critiques, 5 importants), 133 autres constats, filtres et
  cartes avec agent/analyseur réels.
- Rapports : 4 sections présentes (`security`, `debt`, `dependency`, `synthesis`) avec liens
  PDF/JSON/ZIP réels.
- Nouvelle analyse : formulaire réel chargé avec budget par défaut 8 ; suivi du job réel avec
  6 étapes, 100 %, notification « Non demandée ».
- Historique : 2 analyses persistées, liens Consulter/PDF, aucun recalcul.
- Paramètres : radios de langue, préférences, informations backend (SMTP non configuré signalé).
- Bascule en arabe : `html lang="ar" dir="rtl"`, navigation et textes traduits, préférence
  persistée ; retour au français opérationnel.
- Évaluation : 10 rapports persistés (CodeReviewer et SWE-bench séparés) ; détail CLS réel ouvert
  avec 30 échantillons et interprétation.
- PDF réels : `%PDF-`, `Content-Type: application/pdf`, tailles 83 859 octets (fr), 84 446 (en),
  109 660 (ar) ; ZIP 18 823 octets ; JSON sécurité 200.
- Sécurité live : traversée `..%2F..%2Fetc` → 404, type de rapport invalide → 400, analyse
  inconnue → 404 ; interface Flask historique `/` → 200 ; `/api/benchmarks` → 200.

## 10. Limites restantes et transparence

- **Envoi email réel non exécuté** : aucun serveur SMTP réel n'est configuré dans l'environnement
  local. Le circuit SMTP, le contenu localisé, l'envoi unique et l'isolation des échecs sont
  validés par tests avec SMTP simulé ; un test réel nécessite de renseigner `.env` avec un compte
  SMTP autorisé.
- **Aucune nouvelle analyse externe déclenchée pendant la validation navigateur** afin d'éviter
  des appels LLM/PR externes non demandés. Le formulaire, le suivi d'un job réel persisté et le
  flux API/job asynchrone (tests backend) sont validés ; le lancement d'une nouvelle PR reste à
  exécuter par l'utilisateur avec sa configuration LLM.
- **Capture d'écran navigateur indisponible** : le panneau navigateur intégré n'avait pas de
  viewport natif autorisé ; la vérification visuelle interactive a été réalisée via l'arbre
  d'accessibilité/DOM réel et les tests de composants, pas par capture d'écran.
- **Traductions dynamiques** : les libellés, explications génériques, recommandations génériques,
  PDF et emails sont localisés en fr/en/ar. Les textes libres déjà persistés produits par les
  agents (résumés, titres) restent dans leur langue d'origine et sont signalés comme textes
  originaux ; aucune traduction automatique non vérifiée n'est revendiquée.
- **PDF arabe** : dépend de la présence d'une police Unicode système adaptée ; à défaut,
  ReportLab retombe sur Helvetica (les caractères arabes peuvent alors ne pas être rendus
  correctement). Surcharger `CODEGUARD_PDF_FONT`/`CODEGUARD_PDF_FONT_BOLD` si nécessaire.
- **Serveur Flask de développement** : comme l'interface historique, `scripts/run_ui.py` est un
  serveur local de développement, à ne pas exposer publiquement ; le frontend `npm run dev` est
  destiné au développement local.
