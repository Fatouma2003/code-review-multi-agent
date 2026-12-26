import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import EvaluationPage from '../pages/EvaluationPage';
import HistoryPage from '../pages/HistoryPage';
import SettingsPage from '../pages/SettingsPage';
import i18n, { changeAppLanguage } from '../i18n';
import fr from '../i18n/locales/fr.json';
import en from '../i18n/locales/en.json';
import {
  benchmarkDetailFixture,
  benchmarksFixture,
  evalComparableFixture,
  msgDetailFixture,
  refDetailFixture,
  swebenchResolutionDetailFixture,
  swebenchStaticDetailFixture,
} from './fixtures';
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
    createReview: vi.fn(),
    getBenchmarks: vi.fn(),
    getBenchmarkReport: vi.fn(),
    getBenchmarkComparison: vi.fn(),
    getBenchmarkInstance: vi.fn(),
  };
});

import * as api from '../services/api';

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

const historyItems = [
  {
    id: 'demo_shop_42-abcd1234',
    project_name: 'demo/shop',
    pr_url: 'https://github.com/demo/shop/pull/42',
    pr_number: 42,
    date: '2026-12-25T10:00:00+00:00',
    status: 'attention_required',
    status_label: 'Attention requise',
    critical: 1,
    important: 1,
    partial: false,
    reports_available: ['security', 'debt', 'dependency', 'synthesis'],
    pdf_url: '/api/reviews/demo_shop_42-abcd1234/reports/full/pdf',
  },
  {
    id: 'org_tool_7-12345678',
    project_name: 'org/tool',
    pr_url: 'https://github.com/org/tool/pull/7',
    pr_number: 7,
    date: '2026-12-20T08:00:00+00:00',
    status: 'satisfactory',
    status_label: 'Satisfaisant',
    critical: 0,
    important: 1,
    partial: true,
    reports_available: [],
    pdf_url: null,
  },
];

beforeEach(() => {
  vi.clearAllMocks();
  api.getConfig.mockResolvedValue(configFixture);
  api.getDashboard.mockResolvedValue({ review_id: null, categories: [], language: 'fr' });
  api.listReviews.mockResolvedValue({ items: historyItems, total: 2, query: '', language: 'fr' });
  api.getReview.mockResolvedValue({});
  api.getReviewStatus.mockResolvedValue({});
  api.getBenchmarks.mockResolvedValue(benchmarksFixture);
  api.getBenchmarkReport.mockResolvedValue(benchmarkDetailFixture);
  api.getBenchmarkComparison.mockResolvedValue(evalComparableFixture);
  api.getBenchmarkInstance.mockImplementation((_task, _reportId, index) => Promise.resolve({
    sample_id: String(28839 + index),
    index,
    detail: { fields: [{ key: 'label', value: 'non' }], tables: [] },
  }));
});

describe('HistoryPage', () => {
  it('liste les analyses persistées avec leurs liens sans les recalculer', async () => {
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });

    expect(await screen.findAllByText('demo/shop')).not.toHaveLength(0);
    expect(screen.getAllByText('org/tool')).not.toHaveLength(0);
    expect(api.listReviews).toHaveBeenCalledWith('fr', '');
    expect(api.getReview).not.toHaveBeenCalled();
    expect(api.getReviewStatus).not.toHaveBeenCalled();

    expect(screen.getByText(fr.history.partialNote)).toBeInTheDocument();
    expect(screen.getByText(fr.history.itemCount.replace('{{count}}', '2'))).toBeInTheDocument();

    const consultHrefs = screen
      .getAllByRole('link', { name: fr.history.consult })
      .map((link) => link.getAttribute('href'));
    expect(consultHrefs).toContain('/reports?review=demo_shop_42-abcd1234');
    expect(consultHrefs).toContain('/reports?review=org_tool_7-12345678');

    const pdfLinks = screen.getAllByRole('link', { name: new RegExp(`${fr.history.downloadPdf} — demo/shop`) });
    expect(pdfLinks.length).toBe(2);
    for (const link of pdfLinks) {
      expect(link).toHaveAttribute(
        'href',
        '/api/reviews/demo_shop_42-abcd1234/reports/full/pdf?lang=fr',
      );
    }
    expect(screen.getAllByText(fr.history.noPdf).length).toBe(2);
    expect(screen.getAllByText(fr.status.partial).length).toBeGreaterThanOrEqual(1);

    const prLinks = screen
      .getAllByRole('link')
      .filter((link) => link.getAttribute('href')?.includes('github.com/demo/shop/pull/42'));
    expect(prLinks.length).toBeGreaterThanOrEqual(1);
  });

  it('recherche par projet ou Pull Request et permet d’effacer la recherche', async () => {
    api.listReviews
      .mockResolvedValueOnce({ items: historyItems, total: 2, query: '', language: 'fr' })
      .mockResolvedValueOnce({ items: [historyItems[0]], total: 1, query: 'shop', language: 'fr' });
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });
    await screen.findAllByText('demo/shop');

    const input = screen.getByLabelText(fr.history.searchLabel);
    fireEvent.change(input, { target: { value: '  shop  ' } });
    fireEvent.click(screen.getByRole('button', { name: fr.history.searchButton }));

    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', 'shop');
    });
    expect(await screen.findByText(fr.history.itemCount.replace('{{count}}', '1'))).toBeInTheDocument();
    expect(screen.queryByText('org/tool')).not.toBeInTheDocument();
    expect(api.getReview).not.toHaveBeenCalled();

    api.listReviews.mockResolvedValueOnce({ items: historyItems, total: 2, query: '', language: 'fr' });
    fireEvent.click(screen.getByRole('button', { name: fr.history.clear }));
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '');
    });
    expect(input).toHaveValue('');
    expect(await screen.findAllByText('org/tool')).not.toHaveLength(0);
  });

  it('distingue l’historique vide de l’absence de résultats', async () => {
    api.listReviews.mockResolvedValueOnce({ items: [], total: 0, query: '', language: 'fr' });
    const empty = renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });
    expect(await screen.findByText(fr.history.emptyTitle)).toBeInTheDocument();
    expect(screen.queryByText(fr.history.noResultsTitle)).not.toBeInTheDocument();
    empty.unmount();

    api.listReviews
      .mockResolvedValueOnce({ items: historyItems, total: 2, query: '', language: 'fr' })
      .mockResolvedValueOnce({ items: [], total: 0, query: 'zzz', language: 'fr' });
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });
    await screen.findAllByText('demo/shop');
    fireEvent.change(screen.getByLabelText(fr.history.searchLabel), { target: { value: 'zzz' } });
    fireEvent.click(screen.getByRole('button', { name: fr.history.searchButton }));
    expect(await screen.findByText(fr.history.noResultsTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.history.noResultsText)).toBeInTheDocument();
    expect(api.getReview).not.toHaveBeenCalled();
  });

  it('combine les filtres de dépôt, PR, statut, résultat, partial et dates', async () => {
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });
    await screen.findAllByText('demo/shop');

    fireEvent.change(screen.getByLabelText(fr.history.repositoryLabel), { target: { value: 'shop' } });
    fireEvent.change(screen.getByLabelText(fr.history.prLabel), { target: { value: '42' } });
    fireEvent.change(screen.getByLabelText(fr.history.statusLabel), { target: { value: 'done' } });
    fireEvent.change(screen.getByLabelText(fr.history.resultLabel), {
      target: { value: 'attention_required' },
    });
    fireEvent.change(screen.getByLabelText(fr.history.partialLabel), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText(fr.history.dateFrom), { target: { value: '2026-12-01' } });
    fireEvent.change(screen.getByLabelText(fr.history.dateTo), { target: { value: '2026-12-31' } });
    fireEvent.click(screen.getByRole('button', { name: fr.history.applyFilters }));

    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '', {
        repository: 'shop',
        pr: '42',
        status: 'done',
        result: 'attention_required',
        partial: '1',
        date_from: '2026-12-01',
        date_to: '2026-12-31',
        page: 1,
        page_size: 10,
      });
    });
    expect(screen.getByText(new RegExp(`${fr.history.filtersActive} : 7`))).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.history.resetFilters }));
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '');
    });
    expect(screen.getByLabelText(fr.history.repositoryLabel)).toHaveValue('');
    expect(screen.getByLabelText(fr.history.statusLabel)).toHaveValue('');
    expect(screen.getByLabelText(fr.history.partialLabel)).toHaveValue('');
  });

  it('distingue l’absence de résultats avec filtres et permet de réinitialiser', async () => {
    api.listReviews
      .mockResolvedValueOnce({ items: historyItems, total: 2, query: '', language: 'fr' })
      .mockResolvedValueOnce({
        items: [],
        total: 0,
        page: 1,
        page_size: 10,
        total_pages: 0,
        query: '',
        language: 'fr',
      });
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });
    await screen.findAllByText('demo/shop');

    fireEvent.change(screen.getByLabelText(fr.history.repositoryLabel), {
      target: { value: 'inconnu' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.history.applyFilters }));

    expect(await screen.findByText(fr.history.noResultsTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.history.noResultsText)).toBeInTheDocument();
    expect(screen.queryByText(fr.history.emptyTitle)).not.toBeInTheDocument();

    const clearButtons = screen.getAllByRole('button', { name: fr.history.clear });
    fireEvent.click(clearButtons[0]);
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '');
    });
    expect(screen.getByLabelText(fr.history.repositoryLabel)).toHaveValue('');
    expect(await screen.findAllByText('demo/shop')).not.toHaveLength(0);
  });

  it('pagine les résultats, change la taille de page et navigue entre les pages', async () => {
    const pageOne = {
      items: historyItems,
      total: 12,
      page: 1,
      page_size: 10,
      total_pages: 2,
      query: '',
      language: 'fr',
    };
    const pageTwo = {
      items: [historyItems[1]],
      total: 12,
      page: 2,
      page_size: 10,
      total_pages: 2,
      query: '',
      language: 'fr',
    };
    api.listReviews.mockResolvedValue(pageOne);
    renderWithRouter(<HistoryPage />, { route: '/history', path: '/history' });

    await screen.findAllByText('demo/shop');
    expect(screen.getAllByText(fr.history.pageInfo.replace('{{page}}', '1').replace('{{total}}', '2')).length).toBeGreaterThanOrEqual(1);
    const previous = screen.getByRole('button', { name: fr.history.previousPage });
    const next = screen.getByRole('button', { name: fr.history.nextPage });
    expect(previous).toBeDisabled();
    expect(next).not.toBeDisabled();

    api.listReviews.mockResolvedValueOnce(pageTwo);
    fireEvent.click(next);
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '', { page: 2, page_size: 10 });
    });
    expect(await screen.findAllByText('org/tool')).not.toHaveLength(0);
    expect(screen.queryByText('demo/shop')).not.toBeInTheDocument();
    expect(screen.getAllByText(fr.history.pageInfo.replace('{{page}}', '2').replace('{{total}}', '2')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('button', { name: fr.history.previousPage })).not.toBeDisabled();
    expect(screen.getByRole('button', { name: fr.history.nextPage })).toBeDisabled();

    api.listReviews.mockResolvedValueOnce(pageOne);
    fireEvent.click(screen.getByRole('button', { name: fr.history.previousPage }));
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '');
    });
    expect(await screen.findAllByText('demo/shop')).not.toHaveLength(0);

    fireEvent.change(screen.getByLabelText(fr.history.pageSizeLabel), { target: { value: '20' } });
    await waitFor(() => {
      expect(api.listReviews).toHaveBeenLastCalledWith('fr', '', { page: 1, page_size: 20 });
    });
  });
});

describe('SettingsPage', () => {
  it('change la langue, adapte le RTL et conserve la préférence', async () => {
    renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });
    expect(await screen.findByText(fr.settings.title)).toBeInTheDocument();

    const french = screen.getByRole('radio', { name: /Français/ });
    expect(french).toHaveAttribute('aria-checked', 'true');

    fireEvent.click(screen.getByRole('radio', { name: /English/ }));
    await waitFor(() => expect(i18n.language).toBe('en'));
    expect(await screen.findByText(en.settings.title)).toBeInTheDocument();
    expect(document.documentElement.dir).toBe('ltr');
    expect(window.localStorage.getItem('codeguard_lang')).toBe('en');

    fireEvent.click(screen.getByRole('radio', { name: /العربية/ }));
    await waitFor(() => expect(i18n.language).toBe('ar'));
    expect(document.documentElement.dir).toBe('rtl');
    expect(document.documentElement.lang).toBe('ar');
    expect(window.localStorage.getItem('codeguard_lang')).toBe('ar');
    expect(screen.getByRole('radio', { name: /العربية/ })).toHaveAttribute('aria-checked', 'true');
  });

  it('enregistre, valide et réinitialise les préférences de notification', async () => {
    renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });
    expect(await screen.findByText(fr.settings.notificationsTitle)).toBeInTheDocument();

    const emailInput = screen.getByLabelText(fr.settings.emailLabel);
    const prefer = screen.getByRole('checkbox', { name: new RegExp(fr.settings.preferEmailTitle) });
    const save = screen.getByRole('button', { name: fr.settings.save });
    expect(emailInput).toHaveValue('');
    expect(prefer).not.toBeChecked();

    fireEvent.change(emailInput, { target: { value: 'dev@' } });
    fireEvent.click(save);
    expect(await screen.findByText(fr.settings.emailInvalid)).toBeInTheDocument();
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();

    fireEvent.change(emailInput, { target: { value: 'dev@example.com' } });
    fireEvent.click(prefer);
    fireEvent.click(save);
    expect(await screen.findByText(fr.settings.saved)).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem('codeguard_prefs'))).toEqual({
      email: 'dev@example.com',
      preferEmail: true,
    });
    expect(screen.getByText('Adresse email enregistrée : dev@example.com')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.settings.reset }));
    expect(await screen.findByText(fr.settings.resetDone)).toBeInTheDocument();
    expect(emailInput).toHaveValue('');
    expect(prefer).not.toBeChecked();
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();

    fireEvent.click(prefer);
    fireEvent.click(save);
    expect(await screen.findByText(fr.settings.emailInvalid)).toBeInTheDocument();
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();
  });

  it('recharge les préférences stockées sur l’appareil', async () => {
    window.localStorage.setItem(
      'codeguard_prefs',
      JSON.stringify({ email: 'qa@example.com', preferEmail: true }),
    );
    renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });
    expect(await screen.findByText(fr.settings.notificationsTitle)).toBeInTheDocument();
    expect(screen.getByLabelText(fr.settings.emailLabel)).toHaveValue('qa@example.com');
    expect(
      screen.getByRole('checkbox', { name: new RegExp(fr.settings.preferEmailTitle) }),
    ).toBeChecked();
  });

  it('affiche les informations générales réelles et l’accès à l’interface historique', async () => {
    renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });

    expect(await screen.findByText(fr.settings.backendOk)).toBeInTheDocument();
    expect(screen.getByText('1.0.0')).toBeInTheDocument();
    expect(screen.getByText('20 / 100')).toBeInTheDocument();
    expect(screen.getByText(fr.settings.pdfFeature)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.notificationsFeature)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.benchmarksFeature)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.dataTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.limitsTitle)).toBeInTheDocument();

    const legacy = screen.getByRole('link', { name: fr.settings.openLegacy });
    expect(legacy).toHaveAttribute('href', 'http://127.0.0.1:5000/');
    expect(legacy).toHaveAttribute('target', '_blank');
    expect(legacy.getAttribute('rel')).toContain('noopener');

    expect(screen.getByRole('radio', { name: /Français/ })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /English/ })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /العربية/ })).toBeInTheDocument();
  });

  it('signale un SMTP non configuré et un serveur injoignable', async () => {
    api.getConfig.mockResolvedValueOnce({
      ...configFixture,
      features: { ...configFixture.features, notifications: false },
    });
    const disabled = renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });
    expect(await screen.findByText(fr.settings.backendOk)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.smtpDisabledNote)).toBeInTheDocument();
    disabled.unmount();

    api.getConfig.mockRejectedValueOnce(
      Object.assign(new Error('down'), { code: 'network', backendMessage: '' }),
    );
    renderWithRouter(<SettingsPage />, { route: '/settings', path: '/settings' });
    expect(await screen.findByText(fr.errors.network)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.backendError)).toBeInTheDocument();
  });
});

describe('EvaluationPage', () => {
  it('présente les six catégories, les statistiques globales et les badges sans score combiné', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });

    expect(await screen.findByText(fr.evaluation.title)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.subtitle)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.readOnlyNote)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.noCombinedScore)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.separateNote)).toBeInTheDocument();
    expect(screen.getByText(benchmarksFixture.note)).toBeInTheDocument();

    expect(screen.getByText(fr.evaluation.statsTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.stats.categories)).toBeInTheDocument();
    expect(screen.getByText('6 / 6')).toBeInTheDocument();

    const categoryButtons = Array.from(container.querySelectorAll('[data-category]'));
    expect(categoryButtons.map((node) => node.getAttribute('data-category'))).toEqual([
      'ref',
      'msg',
      'cls',
      'swebench_static',
      'swebench_diagnosis',
      'swebench_resolution',
    ]);
    expect(screen.getByText(fr.evaluation.categoriesTitle)).toBeInTheDocument();
    expect(container.querySelector('[data-category="ref"]').textContent).toContain('4');
    expect(container.querySelector('[data-category="cls"]').textContent).toContain('3');
    expect(container.querySelector('[data-category="swebench_resolution"]').textContent).toContain('1');

    const cards = Array.from(container.querySelectorAll('[data-benchmark]'));
    expect(cards).toHaveLength(15);
    const cls200Card = container.querySelector('[data-benchmark="codereviewer_cls_200"]');
    expect(cls200Card.getAttribute('data-category-id')).toBe('cls');
    expect(cls200Card.textContent).toContain(fr.evaluation.categories.cls.title);
    expect(cls200Card.textContent).toContain('F1 = 0.2286 ; exactitude = 0.4600');
    expect(cls200Card.textContent).toContain(fr.evaluation.badges.datasetAvailable);
    expect(cls200Card.textContent).toContain(fr.evaluation.evaluationStatus.completed);
    expect(cls200Card.textContent).toContain(fr.evaluation.executionStatus.succeeded);
    expect(cls200Card.textContent).toContain(fr.evaluation.performanceStatus.not_assessed_by_threshold);
    expect(cls200Card.textContent).toContain(fr.evaluation.sampleCount.replace('{{count}}', '200'));

    const resolutionCard = container.querySelector('[data-benchmark="swebench_resolution"]');
    expect(resolutionCard.textContent).toContain(fr.evaluation.executionStatus.partial);
    expect(resolutionCard.textContent).toContain(fr.evaluation.protocolStatus.partial_protocol);
    expect(resolutionCard.textContent).toContain(fr.evaluation.statusValues.not_evaluated);

    expect(api.getBenchmarks).toHaveBeenCalledWith('fr');
  });

  it('filtre par catégorie, recherche, agent et réinitialise les filtres', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);

    fireEvent.click(container.querySelector('[data-category="cls"]'));
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(3);
    for (const card of container.querySelectorAll('[data-benchmark]')) {
      expect(card.getAttribute('data-category-id')).toBe('cls');
    }
    expect(screen.getByText(fr.evaluation.filters.resultCount.replace('{{count}}', '3'))).toBeInTheDocument();

    const search = screen.getByLabelText(fr.evaluation.filters.search);
    fireEvent.change(search, { target: { value: '200' } });
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(1);
    expect(container.querySelector('[data-benchmark="codereviewer_cls_200"]')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(15);

    fireEvent.change(screen.getByLabelText(fr.evaluation.filters.search), { target: { value: 'introuvable-xyz' } });
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(0);
    expect(screen.getByText(fr.evaluation.noFilteredResults)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
    fireEvent.click(container.querySelector('[data-category="swebench_diagnosis"]'));
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(2);
    expect(screen.getByText('Sensibilité 0 %, faux signaux 20 %, Youden J = -0.2.')).toBeInTheDocument();
  });

  it('trie par date, taille et performance uniquement quand les rapports sont comparables', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);

    const sortSelect = screen.getByLabelText(fr.evaluation.filters.sort);
    const performanceOption = Array.from(sortSelect.querySelectorAll('option'))
      .find((option) => option.value === 'performance');
    expect(performanceOption).toBeDisabled();

    const orderedIds = () => Array.from(container.querySelectorAll('[data-benchmark]'))
      .map((node) => node.getAttribute('data-benchmark'));
    expect(orderedIds()[0]).toBe('codereviewer_cls_cmolloja01_python_scripts_1-u1_b8cb363b');

    fireEvent.change(sortSelect, { target: { value: 'date_asc' } });
    expect(orderedIds()[0]).toBe('codereviewer_cls');

    fireEvent.change(sortSelect, { target: { value: 'sample_desc' } });
    expect(orderedIds()[0]).toBe('codereviewer_cls_200');
    expect(orderedIds()[1]).toBe('codereviewer_msg_200');
    expect(orderedIds()[2]).toBe('codereviewer_ref_200');

    fireEvent.click(container.querySelector('[data-category="cls"]'));
    const clsSort = screen.getByLabelText(fr.evaluation.filters.sort);
    const clsPerformanceOption = Array.from(clsSort.querySelectorAll('option'))
      .find((option) => option.value === 'performance');
    expect(clsPerformanceOption).toBeEnabled();
    fireEvent.change(clsSort, { target: { value: 'performance' } });
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(3);
    expect(orderedIds()[0]).toBe('codereviewer_cls');
  });

  it('affiche les six sections du détail, les métriques N/A, la pagination et le détail d’instance', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);

    const card = container.querySelector('[data-benchmark="codereviewer_cls"]');
    fireEvent.click(within(card).getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));

    expect(await screen.findByRole('heading', { level: 2, name: fr.evaluation.sections.presentation })).toBeInTheDocument();
    expect(api.getBenchmarkReport).toHaveBeenCalledWith('cls', 'codereviewer_cls', 'fr');
    for (const key of ['presentation', 'results', 'visualizations', 'understanding', 'analysis', 'traceability']) {
      expect(container.querySelector(`#evaluation-section-${key}`)).not.toBeNull();
    }
    expect(screen.getByText(fr.evaluation.keyFigures)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.allMetrics)).toBeInTheDocument();

    const macroMetric = container.querySelector('[data-metric="macro_f1"]');
    expect(macroMetric.textContent).toContain(fr.evaluation.metrics.macro_f1.name);
    expect(macroMetric.textContent).toContain(fr.evaluation.valueNA);
    expect(macroMetric.textContent).toContain(fr.evaluation.reasons.binary_only);
    expect(container.textContent).toContain(fr.evaluation.sections.understanding);
    expect(screen.getAllByText(fr.evaluation.metricDocs.accuracy.title).length).toBeGreaterThan(0);
    expect(screen.getAllByText(fr.evaluation.metricDocs.accuracy.formula).length).toBeGreaterThan(0);

    const confusion = container.querySelector('[data-chart="cls_confusion_matrix"]');
    expect(confusion.textContent).toContain(fr.evaluation.charts.actual_class);
    expect(confusion.textContent).toContain(fr.evaluation.charts.predicted_class);
    expect(confusion.textContent).toContain(fr.evaluation.charts.legend);
    expect(confusion.textContent).toContain(fr.evaluation.charts.explanation);
    expect(confusion.textContent).toContain(fr.evaluation.charts.interpretation);
    expect(confusion.textContent).toContain(fr.evaluation.charts.cls_confusion_explanation);

    const analysis = container.querySelector('#evaluation-section-analysis');
    expect(analysis.textContent).toContain(fr.evaluation.analysis.strengths);
    expect(analysis.textContent).toContain(fr.evaluation.analysis.improvements);
    expect(analysis.textContent).toContain(fr.evaluation.analysis.anomalies);
    expect(analysis.textContent).toContain(fr.evaluation.limitations);
    expect(analysis.textContent).toContain(fr.evaluation.analysis.missingData);

    expect(screen.getByText('28839')).toBeInTheDocument();
    expect(screen.getByText('28840')).toBeInTheDocument();
    expect(screen.queryByText('28849')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: fr.evaluation.pagination.next }));
    expect(screen.getByText('28849')).toBeInTheDocument();
    expect(screen.queryByText('28839')).not.toBeInTheDocument();

    const detailButtons = screen.getAllByRole('button', { name: fr.evaluation.table.viewDetail });
    fireEvent.click(detailButtons[0]);
    await waitFor(() => {
      expect(api.getBenchmarkInstance).toHaveBeenCalledWith('cls', 'codereviewer_cls', 10, 'fr');
    });
    const dialog = await screen.findByRole('dialog', { name: fr.evaluation.instanceDetailTitle });
    expect(within(dialog).getByText('28849')).toBeInTheDocument();
    expect(within(dialog).getByText('non')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: fr.evaluation.close }));

    const selector = screen.getByLabelText(fr.evaluation.reportSelector);
    expect(selector).toHaveValue('codereviewer_cls');
    fireEvent.change(selector, { target: { value: 'codereviewer_cls_200' } });
    await waitFor(() => {
      expect(api.getBenchmarkReport).toHaveBeenLastCalledWith('cls', 'codereviewer_cls_200', 'fr');
    });

    fireEvent.click(screen.getByRole('button', { name: new RegExp(fr.evaluation.backToOverview) }));
    expect(await screen.findByText(fr.evaluation.noCombinedScore)).toBeInTheDocument();
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(15);
  });

  it('compare deux évaluations compatibles et refuse les comparaisons incompatibles', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);

    const card = container.querySelector('[data-benchmark="codereviewer_cls"]');
    fireEvent.click(within(card).getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));
    await screen.findByRole('heading', { level: 2, name: fr.evaluation.sections.results });

    const compareSelect = screen.getByLabelText(fr.evaluation.comparison.select);
    expect(Array.from(compareSelect.querySelectorAll('option')).map((option) => option.value)).toEqual([
      '',
      'codereviewer_cls_200',
      'codereviewer_cls_cmolloja01_python_scripts_1-u1_b8cb363b',
    ]);

    fireEvent.change(compareSelect, { target: { value: 'codereviewer_cls_200' } });
    await waitFor(() => {
      expect(api.getBenchmarkComparison).toHaveBeenCalledWith('cls', 'codereviewer_cls', 'codereviewer_cls_200', 'fr');
    });
    expect((await screen.findAllByText(fr.evaluation.comparison.left)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(fr.evaluation.comparison.right).length).toBeGreaterThan(0);
    expect(screen.getByText(fr.evaluation.comparison.absoluteGap)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.comparison.relativeGap)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.interpretations.compare_sample_size_warning
      .replace('{{left}}', '30').replace('{{right}}', '200'))).toBeInTheDocument();

    api.getBenchmarkComparison.mockResolvedValueOnce({
      compatible: false,
      reasons: [{
        code: 'evaluation.interpretations.compare_different_category',
        params: {},
        formats: {},
      }],
      warnings: [],
      left: {},
      right: {},
      rows: [],
    });
    fireEvent.change(compareSelect, { target: { value: 'codereviewer_cls_cmolloja01_python_scripts_1-u1_b8cb363b' } });
    expect(await screen.findByText(fr.evaluation.comparison.disabled)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.interpretations.compare_different_category)).toBeInTheDocument();
  });

  it('affiche les avertissements scientifiques REF, MSG, SWE-bench Resolution et SWE-bench Static', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);

    api.getBenchmarkReport.mockResolvedValueOnce(refDetailFixture);
    fireEvent.click(within(container.querySelector('[data-benchmark="codereviewer_ref_200"]'))
      .getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));
    expect(await screen.findByText(fr.evaluation.warnings.refSyntax)).toBeInTheDocument();
    const refZero = container.querySelector('[data-metric="valid_refinement_rate"]');
    expect(refZero.textContent).toContain(fr.evaluation.statusValues.measured_zero);
    const refFunctional = container.querySelector('[data-metric="functional_validation"]');
    expect(refFunctional.textContent).toContain(fr.evaluation.reasons.no_functional_tests);
    expect(screen.getByText(/Le taux de syntaxe.*94.*200.*200/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: new RegExp(fr.evaluation.backToOverview) }));
    await screen.findByText(fr.evaluation.noCombinedScore);
    api.getBenchmarkReport.mockResolvedValueOnce(msgDetailFixture);
    fireEvent.click(within(container.querySelector('[data-benchmark="codereviewer_msg_200"]'))
      .getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));
    expect(await screen.findByText(fr.evaluation.warnings.msgUnmatched)).toBeInTheDocument();
    expect(container.querySelector('[data-metric="precision_lower_bound"]').textContent).toContain(fr.evaluation.lowerBoundNote);
    const categoryTable = container.querySelector('[data-chart="msg_categories"]');
    expect(categoryTable.textContent).toContain(fr.evaluation.msgCategories.complexity);
    expect(categoryTable.textContent).not.toContain(fr.evaluation.metrics.f1.name);
    expect(screen.queryByText('F1 par catégorie')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: new RegExp(fr.evaluation.backToOverview) }));
    await screen.findByText(fr.evaluation.noCombinedScore);
    api.getBenchmarkReport.mockResolvedValueOnce(swebenchResolutionDetailFixture);
    fireEvent.click(within(container.querySelector('[data-benchmark="swebench_resolution"]'))
      .getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));
    expect(await screen.findByText(fr.evaluation.warnings.resolutionValidNotResolution)).toBeInTheDocument();
    expect(screen.queryByLabelText(fr.evaluation.reportSelector)).not.toBeInTheDocument();
    const resolutionStatus = container.querySelector('[data-metric="confirmed_resolution_status"]');
    expect(resolutionStatus.textContent).toContain(fr.evaluation.valueNA);
    expect(resolutionStatus.textContent).toContain(fr.evaluation.reasons.harness_not_requested);
    expect(container.querySelector('[data-chart="resolution_stages"]').textContent)
      .toContain(fr.evaluation.statusValues.not_evaluated);
    expect(container.textContent).toContain(fr.evaluation.interpretations.resolution_valid_not_resolved
      .replace('{{success}}', '4').replace('{{instances}}', '5'));

    fireEvent.click(screen.getByRole('button', { name: new RegExp(fr.evaluation.backToOverview) }));
    await screen.findByText(fr.evaluation.noCombinedScore);
    api.getBenchmarkReport.mockResolvedValueOnce(swebenchStaticDetailFixture);
    fireEvent.click(within(container.querySelector('[data-benchmark="swebench_static"]'))
      .getByRole('button', { name: new RegExp(fr.evaluation.viewDetails) }));
    expect(await screen.findByText(fr.evaluation.swebenchReminder)).toBeInTheDocument();
    expect(container.querySelector('[data-chart="swebench_pipeline"]').textContent)
      .toContain(fr.evaluation.metrics.harness_judged.name);
    expect(container.querySelector('[data-chart="swebench_instance_status"]').textContent)
      .toContain(fr.evaluation.cellValues.resolved_confirmed);
    expect(container.textContent).toContain(fr.evaluation.interpretations.static_legacy_limitation_corrected
      .replace('{{judged}}', '4').replace('{{resolved}}', '1'));
    expect(api.getBenchmarkInstance).not.toHaveBeenCalled();
  });

  it('conserve les rapports persistés et signale les textes originaux hors français', async () => {
    await changeAppLanguage('en');
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });

    expect(await screen.findByText(en.evaluation.title)).toBeInTheDocument();
    expect(screen.getByText(en.evaluation.subtitle)).toBeInTheDocument();
    expect(screen.getByText(en.evaluation.noCombinedScore)).toBeInTheDocument();
    expect(container.textContent).toContain(en.reports.originalNote);
    const clsCard = container.querySelector('[data-benchmark="codereviewer_cls"]');
    expect(clsCard.textContent).toContain(en.evaluation.categories.cls.title);
    expect(clsCard.textContent).toContain('CodeReviewer — Diff Quality Estimation (CLS)');
    expect(clsCard.textContent).toContain('codereviewer_cls');

    fireEvent.click(within(clsCard).getByRole('button', { name: new RegExp(en.evaluation.viewDetails) }));
    expect(await screen.findByRole('heading', { level: 2, name: en.evaluation.sections.presentation })).toBeInTheDocument();
    expect(screen.getByText(en.reports.originalNote)).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: en.evaluation.sections.results })).toBeInTheDocument();
    expect(container.querySelector('[data-metric="macro_f1"]').textContent)
      .toContain(en.evaluation.reasons.binary_only);
    expect(screen.getByText('28839')).toBeInTheDocument();
    await changeAppLanguage('fr');
  });

  it('distingue l’absence de données persistées d’une erreur de chargement', async () => {
    api.getBenchmarks.mockResolvedValueOnce({ cards: [], errors: [], tasks: [], has_data: false });
    const empty = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    expect(await screen.findByText(fr.evaluation.emptyTitle)).toBeInTheDocument();
    expect(screen.getByText(fr.evaluation.emptyText)).toBeInTheDocument();
    empty.unmount();

    api.getBenchmarks.mockRejectedValueOnce(
      Object.assign(new Error('down'), { code: 'network', backendMessage: '' }),
    );
    renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    expect(await screen.findByText(fr.errors.network)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: fr.common.retry })).toBeInTheDocument();
  });
});
