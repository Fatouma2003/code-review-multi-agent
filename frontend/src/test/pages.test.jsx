import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import DashboardPage from '../pages/DashboardPage';
import IssuesPage from '../pages/IssuesPage';
import NewReviewPage from '../pages/NewReviewPage';
import ReportsPage from '../pages/ReportsPage';
import { changeAppLanguage } from '../i18n';
import fr from '../i18n/locales/fr.json';
import en from '../i18n/locales/en.json';
import { dashboardFixture, reviewFixture } from './fixtures';
import { renderWithRouter } from './helpers';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getConfig: vi.fn(),
    getDashboard: vi.fn(),
    listReviews: vi.fn(),
    getReview: vi.fn(),
    getReviewStatus: vi.fn(),
    precheckReview: vi.fn(),
    createReview: vi.fn(),
    getBenchmarks: vi.fn(),
    getBenchmarkReport: vi.fn(),
  };
});

import * as api from '../services/api';

const REVIEW_ID = reviewFixture.id;

const configFixture = {
  app_name: 'CodeGuard AI',
  language: 'fr',
  supported_languages: ['fr', 'en', 'ar'],
  default_language: 'fr',
  max_llm_calls_default: 20,
  max_llm_calls_limit: 100,
  dataset_pipeline_enabled: true,
  features: { pdf: true, notifications: true, benchmarks: true },
  notes: {},
};

const statusDoneFixture = {
  ...reviewFixture,
  status: 'done',
  status_label: 'Terminée',
  overall_status: 'attention_required',
  overall_status_label: 'Attention requise',
  progress: 100,
};

const runningStages = [
  { key: 'fetch_code', label: 'Récupération du code', status: 'done', status_label: 'Terminée' },
  { key: 'dependency_analysis', label: 'Analyse des dépendances', status: 'in_progress', status_label: 'En cours' },
  { key: 'quality_analysis', label: 'Analyse de la qualité du code', status: 'pending', status_label: 'En attente' },
  { key: 'security_analysis', label: 'Analyse de sécurité', status: 'pending', status_label: 'En attente' },
  { key: 'final_report', label: 'Préparation du rapport final', status: 'pending', status_label: 'En attente' },
  { key: 'email_notification', label: 'Notification email', status: 'skipped', status_label: 'Non demandée' },
];

const statusRunningFixture = {
  ...statusDoneFixture,
  status: 'running',
  status_label: 'En cours',
  overall_status: 'in_progress',
  overall_status_label: 'Analyse en cours',
  progress: 25,
  stages: runningStages,
  notification: {
    requested: true,
    status: 'pending',
    status_label: 'En attente',
    email_masked: 'de***@example.com',
    error: null,
  },
  dataset: {
    requested: true,
    status: 'pending',
    status_label: 'En attente',
    tasks: [
      { kind: 'cls', status: 'pending', report_id: null },
      { kind: 'swebench', status: 'pending', report_id: null },
    ],
  },
};

const precheckPayload = {
  pr_url: 'https://github.com/demo/shop/pull/42',
  workspace_name: 'revue-pr-demo',
  max_llm_calls: 12,
  no_llm: false,
  run_datasets: true,
  notify_email: 'dev@example.com',
};

const precheckReadyFixture = {
  ok: true,
  ready: true,
  pr_url: 'https://github.com/demo/shop/pull/42',
  repository: { owner: 'demo', repository: 'shop', number: 42, full_name: 'demo/shop' },
  pull_request: {
    title: 'Ajout du paiement',
    state: 'open',
    html_url: 'https://github.com/demo/shop/pull/42',
    base_branch: 'main',
    head_branch: 'feature/payment',
  },
  metadata: {
    title: 'Ajout du paiement',
    state: 'open',
    base_branch: 'main',
    head_branch: 'feature/payment',
  },
  checks: [
    { key: 'url_format', status: 'ok' },
    { key: 'repository_access', status: 'ok' },
    { key: 'pull_request_exists', status: 'ok' },
  ],
  warnings: [],
  notification: { requested: true, configured: true },
  submission: precheckPayload,
  language: 'fr',
};

beforeEach(() => {
  vi.clearAllMocks();
  api.getConfig.mockResolvedValue(configFixture);
  api.getDashboard.mockResolvedValue(dashboardFixture);
  api.getReview.mockResolvedValue(reviewFixture);
  api.getReviewStatus.mockResolvedValue(statusDoneFixture);
  api.precheckReview.mockResolvedValue(precheckReadyFixture);
  api.createReview.mockResolvedValue({
    id: REVIEW_ID,
    status: 'queued',
    status_url: `/api/reviews/${REVIEW_ID}/status`,
    review_url: `/api/reviews/${REVIEW_ID}`,
    created_at: '2026-12-25T10:00:00+00:00',
    notification_requested: false,
    language: 'fr',
  });
});

describe('DashboardPage', () => {
  it('propose de lancer une première analyse quand aucun résultat n’existe', async () => {
    api.getDashboard.mockResolvedValue({ review_id: null, categories: [], language: 'fr' });
    renderWithRouter(<DashboardPage />, { route: '/', path: '/' });

    expect(await screen.findByText(fr.dashboard.emptyTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.dashboard.emptyText)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: fr.dashboard.startAnalysis })).toHaveAttribute('href', '/new-review');
  });

  it('résume la dernière analyse réelle sans score artificiel', async () => {
    const { container } = renderWithRouter(<DashboardPage />, { route: '/', path: '/' });

    expect((await screen.findAllByText('demo/shop')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(fr.dashboard.latestAnalysis)).toBeInTheDocument();
    expect(screen.getByText(REVIEW_ID)).toBeInTheDocument();
    expect(screen.getAllByText('Attention requise').length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText('Corrigez les problèmes critiques avant de fusionner cette Pull Request.'),
    ).toBeInTheDocument();

    const labels = screen.getAllByText(/^(Critique|Important|Remarque)$/);
    expect(labels.length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText(/3 problème\(s\) actif\(s\) dans les modifications/)).toBeInTheDocument();
    expect(screen.getByText(/5 constat\(s\) au total/)).toBeInTheDocument();

    expect(screen.getByText(fr.dashboard.statusBreakdown)).toBeInTheDocument();
    expect(container.querySelector('[data-status-count="new"]').textContent).toContain('3');
    expect(container.querySelector('[data-status-count="modified"]').textContent).toContain('0');
    expect(container.querySelector('[data-status-count="fixed"]').textContent).toContain('1');
    expect(container.querySelector('[data-status-count="existing"]').textContent).toContain('1');
    expect(container.querySelector('[data-status-count="unknown"]').textContent).toContain('0');

    expect(screen.getByText(fr.dashboard.distributionsTitle)).toBeInTheDocument();
    const bySeverity = container.querySelector('[data-distribution="by_severity"]');
    const byDomain = container.querySelector('[data-distribution="by_domain"]');
    const byAgent = container.querySelector('[data-distribution="by_agent"]');
    expect(bySeverity.textContent).toContain('Critique');
    expect(byDomain.textContent).toContain('Sécurité');
    expect(byDomain.textContent).toContain('Qualité du code');
    expect(byAgent.textContent).toContain('Agent Sécurité');
    expect(byAgent.textContent).toContain('Agent Dette technique');

    expect(screen.getByText(fr.dashboard.agentsTitle)).toBeInTheDocument();
    const securityAgent = container.querySelector('[data-agent="security"]');
    expect(securityAgent.textContent).toContain('Agent Sécurité');
    expect(securityAgent.textContent).toContain('1');
    expect(container.querySelectorAll('[data-agent]').length).toBe(4);

    expect(screen.getByText(fr.dashboard.evolutionTitle)).toBeInTheDocument();
    const evolutionLink = container.querySelector(`#evolution-title`)
      ? screen.getByRole('link', { name: new RegExp('demo/shop') })
      : null;
    expect(evolutionLink).toHaveAttribute('href', `/reports?review=${REVIEW_ID}`);

    expect(screen.getByText(fr.dashboard.coverageTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.dashboard.coverageSubtitle)).toBeInTheDocument();
    expect(container.querySelector('[data-coverage-agent="security"]')).not.toBeNull();

    expect(screen.getAllByText('Sécurité').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Qualité du code').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Dépendances').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Bon')).toBeInTheDocument();

    const issueHrefs = screen
      .getAllByRole('link', { name: new RegExp(fr.dashboard.viewIssues) })
      .map((link) => link.getAttribute('href'));
    expect(issueHrefs).toContain(`/issues?review=${REVIEW_ID}`);
    expect(issueHrefs).toContain(`/issues?review=${REVIEW_ID}&category=security`);
    expect(issueHrefs).toContain(`/issues?review=${REVIEW_ID}&category=quality`);
    expect(issueHrefs).toContain(`/issues?review=${REVIEW_ID}&category=dependencies`);

    const reportHrefs = screen
      .getAllByRole('link', { name: new RegExp(fr.dashboard.viewReports) })
      .map((link) => link.getAttribute('href'));
    expect(reportHrefs).toContain(`/reports?review=${REVIEW_ID}`);
    expect(reportHrefs).toContain(`/reports?review=${REVIEW_ID}#report-security`);

    expect(screen.getByText(fr.dashboard.privacyNote)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: fr.dashboard.evaluationLink })).toHaveAttribute(
      'href',
      '/evaluation',
    );
  });

  it('signale une analyse en cours avec un lien de suivi réel', async () => {
    api.getDashboard.mockResolvedValue({
      ...dashboardFixture,
      status: 'in_progress',
      status_label: 'Analyse en cours',
    });
    renderWithRouter(<DashboardPage />, { route: '/', path: '/' });

    expect((await screen.findAllByText(fr.dashboard.activeAnalysis)).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('link', { name: new RegExp(fr.dashboard.followProgress) })).toHaveAttribute(
      'href',
      `/new-review?review=${REVIEW_ID}`,
    );
  });

  it('affiche une erreur de chargement avec possibilité de réessayer', async () => {
    api.getDashboard.mockRejectedValueOnce(
      Object.assign(new Error('down'), { code: 'network', backendMessage: '' }),
    );
    renderWithRouter(<DashboardPage />, { route: '/', path: '/' });

    expect(await screen.findByText(fr.errors.network)).toBeInTheDocument();
    const retry = screen.getByRole('button', { name: fr.common.retry });
    api.getDashboard.mockResolvedValueOnce(dashboardFixture);
    fireEvent.click(retry);
    expect((await screen.findAllByText('demo/shop')).length).toBeGreaterThanOrEqual(1);
  });
});

describe('NewReviewPage', () => {
  it('affiche le formulaire avec notification décochée par défaut', async () => {
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });

    expect(await screen.findByText(fr.newReview.formTitle)).toBeInTheDocument();
    expect(await screen.findByPlaceholderText('20')).toBeInTheDocument();
    expect(screen.getByLabelText(/URL de la Pull Request GitHub/)).toHaveValue('');
    expect(screen.getByLabelText(/Espace de travail/)).toHaveValue('');
    expect(screen.getByLabelText(/Budget LLM par analyse/)).toHaveValue(null);
    expect(screen.getByRole('checkbox', { name: /Désactiver les appels LLM/ })).not.toBeChecked();
    expect(screen.getByRole('checkbox', { name: /Exécuter aussi l’évaluation des datasets/ })).not.toBeChecked();
    expect(
      screen.getByRole('checkbox', { name: /M’envoyer un email lorsque l’analyse est terminée/ }),
    ).not.toBeChecked();
    expect(screen.getByLabelText(/Adresse email/)).toHaveValue('');
    expect(screen.getByText(fr.notification.disabledHint)).toBeInTheDocument();
  });

  it('préremplit seulement l’email si la préférence est active, sans cocher la notification', async () => {
    window.localStorage.setItem(
      'codeguard_prefs',
      JSON.stringify({ email: 'dev@example.com', preferEmail: true }),
    );
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });

    expect(await screen.findByPlaceholderText('20')).toBeInTheDocument();
    expect(screen.getByLabelText(/Adresse email/)).toHaveValue('dev@example.com');
    expect(
      screen.getByRole('checkbox', { name: /M’envoyer un email lorsque l’analyse est terminée/ }),
    ).not.toBeChecked();
  });

  it('valide les champs obligatoires, le workspace, le budget et l’email', async () => {
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));
    expect(await screen.findByText(fr.errors.missing_pr_url)).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.validationTitle)).toBeInTheDocument();
    expect(api.precheckReview).not.toHaveBeenCalled();
    expect(api.createReview).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://gitlab.com/demo/shop/pull/42' },
    });
    fireEvent.change(screen.getByLabelText(/Espace de travail/), { target: { value: '../evil' } });
    fireEvent.change(screen.getByLabelText(/Budget LLM par analyse/), { target: { value: '0' } });
    fireEvent.click(
      screen.getByRole('checkbox', { name: /M’envoyer un email lorsque l’analyse est terminée/ }),
    );
    fireEvent.change(screen.getByLabelText(/Adresse email/), { target: { value: 'pas-un-email' } });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));

    expect(await screen.findByText(fr.errors.invalid_pr_url)).toBeInTheDocument();
    expect(screen.getByText(fr.errors.invalid_workspace)).toBeInTheDocument();
    expect(screen.getByText(fr.errors.invalid_max_llm_calls)).toBeInTheDocument();
    expect(screen.getByText(fr.notification.invalidEmail)).toBeInTheDocument();
    expect(api.precheckReview).not.toHaveBeenCalled();
    expect(api.createReview).not.toHaveBeenCalled();
  });

  it('pré-contrôle la PR, affiche le récapitulatif puis envoie le payload réel après confirmation', async () => {
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://github.com/demo/shop/pull/42' },
    });
    fireEvent.change(screen.getByLabelText(/Espace de travail/), { target: { value: 'revue-pr-demo' } });
    fireEvent.change(screen.getByLabelText(/Budget LLM par analyse/), { target: { value: '12' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /Exécuter aussi l’évaluation des datasets/ }));
    fireEvent.click(
      screen.getByRole('checkbox', { name: /M’envoyer un email lorsque l’analyse est terminée/ }),
    );
    fireEvent.change(screen.getByLabelText(/Adresse email/), { target: { value: 'dev@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));

    await waitFor(() => {
      expect(api.precheckReview).toHaveBeenCalledWith(precheckPayload, 'fr');
    });
    expect(api.createReview).not.toHaveBeenCalled();

    expect(await screen.findByText(fr.newReview.confirmTitle)).toBeInTheDocument();
    expect(screen.getByText('Ajout du paiement')).toBeInTheDocument();
    expect(screen.getByText('demo/shop')).toBeInTheDocument();
    expect(screen.getByText('Espace de travail : revue-pr-demo')).toBeInTheDocument();
    expect(screen.getByText('Budget LLM par analyse : 12')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.datasetsYes)).toBeInTheDocument();
    expect(screen.getByText('Notification à dev@example.com')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.notificationReady)).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.checkUrlFormat)).toBeInTheDocument();
    expect(screen.getAllByText(fr.newReview.checkOk).length).toBe(3);

    fireEvent.click(screen.getByRole('button', { name: fr.newReview.confirmLaunch }));

    await waitFor(() => {
      expect(api.createReview).toHaveBeenCalledWith(precheckPayload, 'fr');
    });

    expect(await screen.findByText(fr.newReview.resultReady)).toBeInTheDocument();
    expect(api.getReviewStatus).toHaveBeenCalledWith(REVIEW_ID, 'fr');
    expect(screen.getByText('demo/shop')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.doneNote)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: new RegExp(fr.newReview.viewIssues) })).toHaveAttribute(
      'href',
      `/issues?review=${REVIEW_ID}`,
    );
    expect(screen.getByRole('link', { name: new RegExp(fr.newReview.viewReports) })).toHaveAttribute(
      'href',
      `/reports?review=${REVIEW_ID}`,
    );
  });

  it('permet de modifier les paramètres avant confirmation sans lancer l’analyse', async () => {
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://github.com/demo/shop/pull/42' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));
    expect(await screen.findByText(fr.newReview.confirmTitle)).toBeInTheDocument();
    expect(api.createReview).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: fr.newReview.modify }));
    expect(await screen.findByText(fr.newReview.formTitle)).toBeInTheDocument();
    expect(screen.getByLabelText(/URL de la Pull Request GitHub/)).toHaveValue(
      'https://github.com/demo/shop/pull/42',
    );
    expect(api.createReview).not.toHaveBeenCalled();
  });

  it('permet de lancer directement sans pré-contrôle GitHub', async () => {
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://github.com/demo/shop/pull/42' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.directLaunch }));

    await waitFor(() => {
      expect(api.createReview).toHaveBeenCalledWith(
        {
          pr_url: 'https://github.com/demo/shop/pull/42',
          workspace_name: null,
          max_llm_calls: null,
          no_llm: false,
          run_datasets: false,
          notify_email: null,
        },
        'fr',
      );
    });
    expect(api.precheckReview).not.toHaveBeenCalled();
    expect(await screen.findByText(fr.newReview.resultReady)).toBeInTheDocument();
  });

  it('signale un pré-contrôle impossible et propose le lancement direct', async () => {
    api.precheckReview.mockResolvedValueOnce({
      ok: false,
      ready: false,
      error: { code: 'repository_inaccessible', message: 'Dépôt inaccessible.' },
    });
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://github.com/demo/shop/pull/42' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));

    expect(await screen.findByText('Dépôt inaccessible.')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.precheckErrorTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.precheckDirectHint)).toBeInTheDocument();
    expect(api.createReview).not.toHaveBeenCalled();

    const directButtons = screen.getAllByRole('button', { name: fr.newReview.directLaunch });
    fireEvent.click(directButtons[0]);
    await waitFor(() => {
      expect(api.createReview).toHaveBeenCalledTimes(1);
    });
  });

  it('signale un conflit 409 sans masquer l’analyse existante', async () => {
    api.createReview.mockRejectedValueOnce(
      Object.assign(new Error('conflict'), {
        status: 409,
        code: 'review_conflict',
        backendMessage: 'Une analyse est déjà en cours pour cette Pull Request.',
      }),
    );
    renderWithRouter(<NewReviewPage />, { route: '/new-review', path: '/new-review' });
    await screen.findByPlaceholderText('20');

    fireEvent.change(screen.getByLabelText(/URL de la Pull Request GitHub/), {
      target: { value: 'https://github.com/demo/shop/pull/42' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.precheckButton }));
    await screen.findByText(fr.newReview.confirmTitle);
    fireEvent.click(screen.getByRole('button', { name: fr.newReview.confirmLaunch }));

    expect(await screen.findByText(fr.newReview.activeExistingTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.activeExistingText)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: new RegExp(fr.nav.history) })).toHaveAttribute('href', '/history');
    expect(screen.getByText(fr.errors.review_conflict)).toBeInTheDocument();
  });

  it('affiche uniquement les étapes réellement terminées pendant l’analyse', async () => {
    api.getReviewStatus.mockResolvedValue(statusRunningFixture);
    const { container } = renderWithRouter(<NewReviewPage />, {
      route: `/new-review?review=${REVIEW_ID}`,
      path: '/new-review',
    });

    expect(await screen.findByText(fr.newReview.runningNote)).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.progressSubtitle)).toBeInTheDocument();
    expect(screen.queryByText(fr.newReview.resultReady)).not.toBeInTheDocument();

    const statusOf = (key) => container.querySelector(`[data-stage="${key}"]`).getAttribute('data-stage-status');
    expect(statusOf('fetch_code')).toBe('done');
    expect(statusOf('dependency_analysis')).toBe('in_progress');
    expect(statusOf('quality_analysis')).toBe('pending');
    expect(statusOf('security_analysis')).toBe('pending');
    expect(statusOf('final_report')).toBe('pending');
    expect(statusOf('email_notification')).toBe('skipped');

    const finalStage = container.querySelector('[data-stage="final_report"]');
    expect(finalStage.textContent).not.toContain('Terminée');
    expect(finalStage.textContent).toContain('En attente');

    expect(screen.getByText('25%')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.datasetTitle)).toBeInTheDocument();
    expect(screen.getByText('CodeReviewer — CLS')).toBeInTheDocument();
    expect(screen.getByText('SWE-bench')).toBeInTheDocument();
    expect(screen.getByText('de***@example.com')).toBeInTheDocument();
    expect(screen.getAllByText(fr.stageStatus.pending).length).toBeGreaterThanOrEqual(1);
  });

  it('affiche l’erreur réelle du moteur sans rapport de succès', async () => {
    api.getReviewStatus.mockResolvedValue({
      ...statusDoneFixture,
      status: 'error',
      status_label: 'Erreur',
      overall_status: 'error',
      overall_status_label: 'Analyse en erreur',
      error: { code: 'engine_error', message: 'Le dépôt est inaccessible.' },
      summary: { critical: 0, important: 0, remarks: 0, unclassified: 0, total: 0, fixed: 0, existing: 0, unknown_scope: 0, all: 0 },
    });
    renderWithRouter(<NewReviewPage />, {
      route: `/new-review?review=${REVIEW_ID}`,
      path: '/new-review',
    });

    expect(await screen.findByText(fr.newReview.resultError)).toBeInTheDocument();
    expect(screen.getByText('Le dépôt est inaccessible.')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.errorNote)).toBeInTheDocument();
    expect(screen.queryByText(fr.newReview.resultReady)).not.toBeInTheDocument();
  });

  it('signale une analyse introuvable', async () => {
    api.getReviewStatus.mockRejectedValue(
      Object.assign(new Error('missing'), {
        status: 404,
        code: 'review_not_found',
        backendMessage: 'Analyse introuvable.',
      }),
    );
    renderWithRouter(<NewReviewPage />, {
      route: '/new-review?review=inconnue-1234',
      path: '/new-review',
    });

    const notFound = await screen.findAllByText(fr.errors.review_not_found);
    expect(notFound.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('link', { name: fr.newReview.backToForm })).toHaveAttribute('href', '/new-review');
  });
});

describe('IssuesPage', () => {
  const route = `/issues?review=${REVIEW_ID}`;

  it('regroupe les problèmes actifs par gravité et conserve les autres constats à part', async () => {
    const { container } = renderWithRouter(<IssuesPage />, { route, path: '/issues' });

    expect(await screen.findByText('demo/shop')).toBeInTheDocument();
    expect(api.getReview).toHaveBeenCalledWith(REVIEW_ID, 'fr');

    const groups = Array.from(container.querySelectorAll('[data-group]')).filter((node) =>
      ['critical', 'important', 'remark'].includes(node.getAttribute('data-group')),
    );
    expect(groups.map((node) => node.getAttribute('data-group'))).toEqual([
      'critical',
      'important',
      'remark',
    ]);
    expect(groups[0].textContent).toContain('Injection SQL');
    expect(groups[1].textContent).toContain('Complexité excessive : run');
    expect(groups[2].textContent).toContain('Code mort');
    expect(screen.queryByText('Fonction corrigée')).not.toBeInTheDocument();
    expect(screen.queryByText('Fonction préexistante')).not.toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '3').replace('{{total}}', '3'))).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: new RegExp(fr.issues.otherTab) }));
    expect(screen.getByText('Fonction corrigée')).toBeInTheDocument();
    expect(screen.getByText('Fonction préexistante')).toBeInTheDocument();
    expect(container.querySelector('[data-group="other"]')).not.toBeNull();
    expect(screen.queryByText('Injection SQL')).not.toBeInTheDocument();
    expect(screen.getAllByText(fr.issues.fixedBadge).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(fr.issues.existingBadge).length).toBeGreaterThanOrEqual(1);
  });

  it('filtre par gravité, par domaine et depuis l’URL', async () => {
    const { container } = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');

    fireEvent.click(screen.getByRole('button', { name: fr.severity.critical }));
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.queryByText('Complexité excessive : run')).not.toBeInTheDocument();
    expect(container.querySelector('[data-group="important"]')).toBeNull();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '1').replace('{{total}}', '3'))).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.issues.all }));
    fireEvent.change(screen.getByLabelText(fr.issues.filterCategory), { target: { value: 'quality' } });
    expect(screen.getByText('Complexité excessive : run')).toBeInTheDocument();
    expect(screen.getByText('Code mort')).toBeInTheDocument();
    expect(screen.queryByText('Injection SQL')).not.toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '2').replace('{{total}}', '3'))).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.severity.critical }));
    expect(screen.getByText(fr.issues.noIssuesFound)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: fr.issues.all }));
    expect(screen.getByText('Complexité excessive : run')).toBeInTheDocument();
  });

  it('applique le filtre de domaine présent dans l’URL', async () => {
    renderWithRouter(<IssuesPage />, {
      route: `/issues?review=${REVIEW_ID}&category=security`,
      path: '/issues',
    });
    await screen.findByText('demo/shop');
    expect(screen.getByLabelText(fr.issues.filterCategory)).toHaveValue('security');
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.queryByText('Complexité excessive : run')).not.toBeInTheDocument();
  });

  it('affiche l’identifiant, le statut explicite et les trois blocs preuve, interprétation et recommandation', async () => {
    const { container } = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');

    const securityIssue = container.querySelector('[data-issue-id="sec-1"]');
    expect(securityIssue).not.toBeNull();
    expect(securityIssue.getAttribute('data-issue-status')).toBe('new');
    expect(securityIssue.textContent).toContain('#sec-1');
    expect(securityIssue.querySelector('[data-status-badge="new"]').textContent).toContain('Nouveau');
    expect(securityIssue.querySelector('[data-source-block="evidence"]').textContent).toContain(
      'cursor.execute',
    );
    expect(securityIssue.querySelector('[data-source-block="interpretation"]').textContent).toContain(
      'Une entrée utilisateur est insérée directement dans une requête SQL.',
    );
    expect(securityIssue.querySelector('[data-source-block="recommendation"]').textContent).toContain(
      'Utilisez des requêtes paramétrées.',
    );

    const noEvidenceIssue = container.querySelector('[data-issue-id="td-1"]');
    expect(noEvidenceIssue.querySelector('[data-source-block="evidence"]').textContent).toContain(
      'Aucune preuve détaillée fournie pour ce constat.',
    );

    fireEvent.click(screen.getByRole('tab', { name: new RegExp(fr.issues.otherTab) }));
    const fixedIssue = container.querySelector('[data-issue-id="td-3"]');
    const existingIssue = container.querySelector('[data-issue-id="td-4"]');
    expect(fixedIssue.getAttribute('data-issue-status')).toBe('fixed');
    expect(fixedIssue.textContent).toContain('#td-3');
    expect(fixedIssue.textContent).toContain(fr.issues.statusFixed);
    expect(existingIssue.getAttribute('data-issue-status')).toBe('existing');
    expect(existingIssue.textContent).toContain('#td-4');
    expect(existingIssue.textContent).toContain(fr.issues.statusExisting);
  });

  it('combine recherche, agent, statut, fichier et réinitialise tous les filtres', async () => {
    const { container } = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');

    const search = screen.getByLabelText(fr.issues.searchLabel);
    fireEvent.change(search, { target: { value: 'sec-1' } });
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.queryByText('Complexité excessive : run')).not.toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '1').replace('{{total}}', '3'))).toBeInTheDocument();
    fireEvent.change(search, { target: { value: '' } });

    fireEvent.change(screen.getByLabelText(fr.issues.filterAgent), { target: { value: 'technical_debt' } });
    expect(screen.getByText('Complexité excessive : run')).toBeInTheDocument();
    expect(screen.getByText('Code mort')).toBeInTheDocument();
    expect(screen.queryByText('Injection SQL')).not.toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '2').replace('{{total}}', '3'))).toBeInTheDocument();

    const statusSelect = screen.getByLabelText(fr.issues.filterStatus);
    fireEvent.change(statusSelect, { target: { value: 'fixed' } });
    expect(screen.getByRole('tab', { name: new RegExp(fr.issues.otherTab) })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByText('Fonction corrigée')).toBeInTheDocument();
    expect(screen.queryByText('Fonction préexistante')).not.toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '1').replace('{{total}}', '2'))).toBeInTheDocument();

    fireEvent.change(statusSelect, { target: { value: 'existing' } });
    expect(screen.getByText('Fonction préexistante')).toBeInTheDocument();
    expect(screen.queryByText('Fonction corrigée')).not.toBeInTheDocument();

    const fileInput = screen.getByLabelText(fr.issues.filterFile);
    fireEvent.change(fileInput, { target: { value: 'legacy' } });
    expect(screen.getByText('Fonction préexistante')).toBeInTheDocument();
    fireEvent.change(fileInput, { target: { value: 'old.py' } });
    expect(screen.getByText(fr.issues.noIssuesFound)).toBeInTheDocument();

    const resetButtons = screen.getAllByRole('button', { name: fr.issues.resetAllFilters });
    fireEvent.click(resetButtons[0]);

    expect(screen.getByRole('tab', { name: new RegExp(fr.issues.activeTab) })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByText('Injection SQL')).toBeInTheDocument();
    expect(screen.getByText('Complexité excessive : run')).toBeInTheDocument();
    expect(screen.getByText('Code mort')).toBeInTheDocument();
    expect(screen.getByText(fr.issues.showingCount.replace('{{shown}}', '3').replace('{{total}}', '3'))).toBeInTheDocument();
    expect(screen.getByLabelText(fr.issues.searchLabel)).toHaveValue('');
    expect(screen.getByLabelText(fr.issues.filterAgent)).toHaveValue('all');
    expect(screen.getByLabelText(fr.issues.filterStatus)).toHaveValue('all');
    expect(screen.getByLabelText(fr.issues.filterFile)).toHaveValue('');
    expect(container.querySelector('[data-issue-id="sec-1"]')).not.toBeNull();
  });

  it('affiche « Bon » uniquement quand l’analyse est terminée sans problème actif et non partielle', async () => {
    const cleanIssues = reviewFixture.issues.filter((issue) => issue.scope !== 'active');
    api.getReview.mockResolvedValue({
      ...reviewFixture,
      issues: cleanIssues,
      status: 'satisfactory',
      status_label: 'Satisfaisant',
      summary: { critical: 0, important: 0, remarks: 0, unclassified: 0, total: 0, fixed: 1, existing: 1, unknown_scope: 0, all: 2 },
    });
    const { container, unmount } = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');

    const good = container.querySelector('[data-group="good"]');
    expect(good).not.toBeNull();
    expect(good.textContent).toContain(fr.issues.groupGood);
    expect(good.textContent).toContain(fr.issues.goodHint);
    expect(good.textContent).toContain('Bonne séparation des modules.');
    expect(screen.getByText(fr.issues.strengthsTitle)).toBeInTheDocument();
    unmount();

    api.getReview.mockResolvedValue({
      ...reviewFixture,
      issues: cleanIssues,
      partial: true,
      summary: { critical: 0, important: 0, remarks: 0, unclassified: 0, total: 0, fixed: 1, existing: 1, unknown_scope: 0, all: 2 },
    });
    const partialView = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');
    expect(partialView.container.querySelector('[data-group="good"]')).toBeNull();
    expect(screen.getByText(fr.dashboard.partialNote)).toBeInTheDocument();
    partialView.unmount();

    api.getReview.mockResolvedValue({
      ...reviewFixture,
      issues: cleanIssues,
      status: 'in_progress',
      status_label: 'Analyse en cours',
      job_status: 'running',
      summary: { critical: 0, important: 0, remarks: 0, unclassified: 0, total: 0, fixed: 0, existing: 0, unknown_scope: 0, all: 0 },
    });
    const runningView = renderWithRouter(<IssuesPage />, { route, path: '/issues' });
    await screen.findByText('demo/shop');
    expect(runningView.container.querySelector('[data-group="good"]')).toBeNull();
    expect(screen.getByText(fr.newReview.resultRunning)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: new RegExp(fr.dashboard.followProgress) })).toHaveAttribute(
      'href',
      `/new-review?review=${REVIEW_ID}`,
    );
  });
});

describe('ReportsPage', () => {
  const route = `/reports?review=${REVIEW_ID}`;

  it('affiche les cinq rapports dont le rapport global, les actions PDF/JSON et les détails techniques', async () => {
    const { container } = renderWithRouter(<ReportsPage />, { route, path: '/reports' });

    expect(await screen.findByText('demo/shop')).toBeInTheDocument();
    expect(api.getReview).toHaveBeenCalledWith(REVIEW_ID, 'fr');

    const sections = Array.from(container.querySelectorAll('[data-report]'));
    expect(sections.map((node) => node.getAttribute('data-report'))).toEqual([
      'global',
      'security',
      'debt',
      'dependency',
      'synthesis',
    ]);
    expect(sections[0].textContent).toContain('Rapport global');
    expect(sections[0].textContent).toContain(fr.reports.derivedReport);
    expect(sections[0].textContent).toContain(fr.coverage.title);
    expect(sections[0].querySelector('[data-counts-scope="all_findings"]')).not.toBeNull();
    expect(sections[1].textContent).toContain('Sécurité');
    expect(sections[2].textContent).toContain('Qualité du code et dette technique');
    expect(sections[3].textContent).toContain('Dépendances et architecture');
    expect(sections[4].textContent).toContain('Synthèse finale');
    expect(sections[4].querySelector('[data-global-counts="true"]')).not.toBeNull();

    const fullPdfLinks = screen.getAllByRole('link', { name: fr.reports.downloadFullPdf });
    expect(fullPdfLinks.length).toBeGreaterThanOrEqual(1);
    for (const link of fullPdfLinks) {
      expect(link).toHaveAttribute('href', `/api/reviews/${REVIEW_ID}/reports/full/pdf?lang=fr`);
    }
    expect(screen.getByRole('link', { name: fr.reports.downloadZip })).toHaveAttribute(
      'href',
      `/api/reviews/${REVIEW_ID}/download`,
    );
    const zipLink = screen.getByRole('link', { name: fr.reports.downloadZip });
    expect(zipLink).toHaveAttribute('download');

    expect(screen.getByText(fr.reports.pdfNote)).toBeInTheDocument();
    expect(screen.getByText(fr.reports.jsonNote)).toBeInTheDocument();

    const globalSection = sections[0];
    expect(globalSection.querySelector('a[href$="/reports/global/pdf?lang=fr"]')).not.toBeNull();
    expect(globalSection.querySelector('a[href$="/download?type=global"]')).not.toBeNull();

    const securitySection = sections[1];
    expect(securitySection.querySelector('a[href$="/reports/security/pdf?lang=fr"]')).not.toBeNull();
    expect(securitySection.querySelector('a[href$="/download?type=security"]')).not.toBeNull();
    expect(securitySection.textContent).not.toContain('abc123');

    fireEvent.click(
      within(securitySection).getByRole('button', { name: fr.reports.technicalDetails }),
    );
    expect(securitySection.textContent).toContain('abc123');
    expect(securitySection.textContent).toContain('def456');
    expect(securitySection.textContent).toContain('cursor.execute("SELECT * FROM users")');
  });

  it('génère les liens PDF dans la langue sélectionnée sans traduire les résultats persistés', async () => {
    await changeAppLanguage('en');
    const { container } = renderWithRouter(<ReportsPage />, { route, path: '/reports' });

    expect(await screen.findByText('demo/shop')).toBeInTheDocument();
    const fullPdfLink = screen.getAllByRole('link', { name: en.reports.downloadFullPdf })[0];
    expect(fullPdfLink).toHaveAttribute('href', `/api/reviews/${REVIEW_ID}/reports/full/pdf?lang=en`);
    expect(screen.getByRole('link', { name: en.reports.downloadZip })).toBeInTheDocument();

    const sections = Array.from(container.querySelectorAll('[data-report]'));
    expect(sections).toHaveLength(5);
    expect(sections[0].getAttribute('data-report')).toBe('global');
    expect(sections[0].textContent).toContain(en.reports.derivedReport);
    expect(sections[1].getAttribute('data-report')).toBe('security');
    expect(sections[1].textContent).toContain('Sécurité');
    expect(sections[1].textContent).toContain('1 problème critique de sécurité a été détecté.');
    expect(sections[1].textContent).toContain(en.reports.originalNote);
    expect(sections[1].querySelector('a[href$="/reports/security/pdf?lang=en"]')).not.toBeNull();
    expect(screen.getAllByRole('button', { name: en.reports.technicalDetails }).length).toBeGreaterThanOrEqual(1);
  });

  it('signale une analyse en cours ou en erreur sans inventer de rapports', async () => {
    api.getReview.mockResolvedValue({
      ...reviewFixture,
      job_status: 'running',
      status: 'in_progress',
      status_label: 'Analyse en cours',
      reports: [],
    });
    const running = renderWithRouter(<ReportsPage />, { route, path: '/reports' });
    expect(await screen.findByText('demo/shop')).toBeInTheDocument();
    expect(screen.getByText(fr.newReview.resultRunning)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: fr.reports.downloadFullPdf })).not.toBeInTheDocument();
    expect(running.container.querySelector('[data-report]')).toBeNull();
    running.unmount();

    api.getReview.mockResolvedValue({
      ...reviewFixture,
      job_status: 'error',
      status: 'error',
      status_label: 'Analyse en erreur',
      error: { code: 'engine_error', message: 'Le moteur a échoué.' },
      reports: [],
    });
    const errored = renderWithRouter(<ReportsPage />, { route, path: '/reports' });
    expect(await screen.findByText('Le moteur a échoué.')).toBeInTheDocument();
    expect(errored.container.querySelector('[data-report]')).toBeNull();
    expect(screen.queryByRole('link', { name: fr.reports.downloadFullPdf })).not.toBeInTheDocument();
  });
});
