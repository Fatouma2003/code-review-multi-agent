import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import EvaluationPage from '../pages/EvaluationPage';
import i18n, { changeAppLanguage } from '../i18n';
import fr from '../i18n/locales/fr.json';
import en from '../i18n/locales/en.json';
import ar from '../i18n/locales/ar.json';
import { formatDate } from '../utils/format';
import {
  benchmarkDetailFixture,
  benchmarksFixture,
  evalComparableFixture,
  msgDetailFixture,
  refDetailFixture,
  swebenchDiagnosisDetailFixture,
  swebenchResolutionDetailFixture,
  swebenchStaticDetailFixture,
} from './fixtures';
import { renderWithRouter } from './helpers';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getConfig: vi.fn(),
    getBenchmarks: vi.fn(),
    getBenchmarkReport: vi.fn(),
    getBenchmarkComparison: vi.fn(),
    getBenchmarkInstance: vi.fn(),
  };
});

import * as api from '../services/api';

const EXACT_FR_TITLE = 'Évaluation des performances du système';
const EXACT_FR_SUBTITLE = 'Analyse des performances de CodeGuard AI sur des datasets de référence indépendants, avec des métriques explicables, des résultats vérifiables et leurs limites scientifiques.';
const EXACT_MSG_WARNING = 'Un finding non apparié n’est pas nécessairement une erreur : il peut correspondre à un problème réel qui n’existe pas dans les commentaires de référence.';
const EXACT_REF_WARNING = 'Le taux de syntaxe inclut ici du code original inchangé. Il ne démontre pas que l’agent a produit des corrections syntaxiquement valides. Aucun test fonctionnel n’a été exécuté.';
const EXACT_RESOLUTION_WARNING = 'La génération d’un patch valide ne signifie pas que le problème est résolu. La résolution ne peut être confirmée qu’après l’exécution et la validation du harness.';

function lookup(root, path) {
  return path.split('.').reduce((node, key) => (node ? node[key] : undefined), root);
}

function flatten(node, prefix = '') {
  return Object.entries(node).flatMap(([key, value]) => {
    const full = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) return flatten(value, full);
    return [[full, value]];
  });
}

async function openDetail(container, cardId) {
  const card = container.querySelector(`[data-benchmark="${cardId}"]`);
  expect(card).not.toBeNull();
  fireEvent.click(within(card).getByRole('button', { name: new RegExp(lookup(fr, 'evaluation.viewDetails')) }));
  await screen.findByRole('heading', { level: 2, name: lookup(fr, 'evaluation.sections.results') });
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getBenchmarks.mockResolvedValue(benchmarksFixture);
  api.getBenchmarkReport.mockResolvedValue(benchmarkDetailFixture);
  api.getBenchmarkComparison.mockResolvedValue(evalComparableFixture);
  api.getBenchmarkInstance.mockImplementation((_task, _reportId, index) => Promise.resolve({
    sample_id: String(28839 + index),
    index,
    detail: { fields: [{ key: 'label', value: 'non' }], tables: [] },
  }));
});

describe('EvaluationPage — exigences scientifiques et UX', () => {
  it('affiche le titre et le sous-titre français exacts, six catégories et les statistiques réelles', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });

    expect(await screen.findByText(EXACT_FR_TITLE)).toBeInTheDocument();
    expect(screen.getByText(EXACT_FR_SUBTITLE)).toBeInTheDocument();
    expect(fr.evaluation.title).toBe(EXACT_FR_TITLE);
    expect(fr.evaluation.subtitle).toBe(EXACT_FR_SUBTITLE);

    const categoryButtons = Array.from(container.querySelectorAll('[data-category]'));
    expect(categoryButtons.map((node) => node.getAttribute('data-category'))).toEqual([
      'ref',
      'msg',
      'cls',
      'swebench_static',
      'swebench_diagnosis',
      'swebench_resolution',
    ]);
    expect(container.querySelectorAll('[data-benchmark]')).toHaveLength(15);

    const stats = container.querySelector('[aria-labelledby="evaluation-stats-title"]');
    expect(stats.textContent).toContain(fr.evaluation.stats.available);
    expect(stats.textContent).toContain(fr.evaluation.stats.completed);
    expect(stats.textContent).toContain(fr.evaluation.stats.not_evaluated);
    expect(stats.textContent).toContain('15');
    expect(stats.textContent).toContain('6 / 6');
    expect(stats.textContent).toContain(formatDate(benchmarksFixture.global_stats.last_evaluation_at, 'fr'));

    const clsCard = container.querySelector('[data-benchmark="codereviewer_cls_200"]');
    expect(clsCard.textContent).toContain(fr.evaluation.performanceStatus.not_assessed_by_threshold);
    expect(clsCard.textContent).not.toContain(fr.evaluation.performanceStatus.satisfactory);

    const resolutionCard = container.querySelector('[data-benchmark="swebench_resolution"]');
    expect(resolutionCard.textContent).toContain(fr.evaluation.statusValues.not_evaluated);
    expect(resolutionCard.textContent).toContain(fr.evaluation.protocolStatus.partial_protocol);
  });

  it('combine les filtres agent, dataset, statut, période et recherche puis réinitialise', async () => {
    const nowSpy = vi.spyOn(Date, 'now').mockReturnValue(Date.parse('2027-01-01T12:00:00+00:00'));
    try {
      const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
      await screen.findByText(fr.evaluation.readOnlyNote);
      const cards = () => Array.from(container.querySelectorAll('[data-benchmark]'));

      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.agent), {
        target: { value: 'evaluation.agents.refDeterministic' },
      });
      expect(cards()).toHaveLength(4);
      expect(cards().every((card) => card.getAttribute('data-category-id') === 'ref')).toBe(true);

      fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.dataset), {
        target: { value: 'CodeReviewer — Diff Quality Estimation (CLS)' },
      });
      expect(cards()).toHaveLength(3);
      expect(cards().every((card) => card.getAttribute('data-category-id') === 'cls')).toBe(true);

      fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.status), {
        target: { value: 'partial_protocol' },
      });
      expect(cards()).toHaveLength(1);
      expect(cards()[0].getAttribute('data-benchmark')).toBe('swebench_resolution');

      fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.period), { target: { value: '7' } });
      expect(cards()).toHaveLength(5);
      for (const card of cards()) {
        expect(card.getAttribute('data-benchmark')).toMatch(/-u1_b8cb363b$/);
      }

      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.period), { target: { value: '30' } });
      expect(cards()).toHaveLength(15);

      fireEvent.change(screen.getByLabelText(fr.evaluation.filters.search), {
        target: { value: 'codereviewer_ref_llm' },
      });
      expect(cards()).toHaveLength(1);
      expect(cards()[0].getAttribute('data-benchmark')).toBe('codereviewer_ref_llm');

      fireEvent.click(screen.getByRole('button', { name: fr.evaluation.filters.reset }));
      expect(cards()).toHaveLength(15);
      expect(screen.getByLabelText(fr.evaluation.filters.search)).toHaveValue('');
      expect(screen.getByLabelText(fr.evaluation.filters.period)).toHaveValue('all');
    } finally {
      nowSpy.mockRestore();
    }
  }, 15000);

  it('affiche définition, unité, valeur, statut, fraction et formule, et ouvre l’aide pédagogique au clavier', async () => {
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);
    await openDetail(container, 'codereviewer_cls');

    const rows = Array.from(container.querySelectorAll('tbody tr[data-metric]'));
    const accuracyRow = rows.find((row) => row.getAttribute('data-metric') === 'accuracy');
    expect(accuracyRow).toBeDefined();
    expect(accuracyRow.textContent).toContain(fr.evaluation.metrics.accuracy.name);
    expect(accuracyRow.textContent).toContain(fr.evaluation.metricDocs.accuracy.definition);
    expect(accuracyRow.textContent).toContain(fr.evaluation.units.percent);
    expect(accuracyRow.textContent).toContain(fr.evaluation.statusValues.measured);
    expect(accuracyRow.textContent).toContain('18 / 30');
    expect(accuracyRow.textContent).toContain(fr.evaluation.metrics.accuracy.formula);
    expect(accuracyRow.textContent).toContain(
      new Intl.NumberFormat('fr', { style: 'percent', maximumFractionDigits: 1 }).format(0.6),
    );

    const macroRow = rows.find((row) => row.getAttribute('data-metric') === 'macro_f1');
    expect(macroRow.textContent).toContain(fr.evaluation.valueNA);
    expect(macroRow.textContent).toContain(fr.evaluation.reasons.binary_only);
    expect(macroRow.textContent).toContain(fr.evaluation.statusValues.not_applicable);
    expect(macroRow.textContent).toContain(fr.evaluation.units.decimal);
    expect(macroRow.textContent).not.toContain(fr.evaluation.statusValues.measured);

    const infoButton = within(accuracyRow).getByRole('button', {
      name: `${fr.evaluation.understanding.moreInfo} : ${fr.evaluation.metrics.accuracy.name}`,
    });
    fireEvent.click(infoButton);
    const dialog = await screen.findByRole('dialog', { name: fr.evaluation.metricDocs.accuracy.title });
    for (const field of ['definition', 'objective', 'formula', 'example', 'high', 'low', 'limits']) {
      expect(within(dialog).getByText(fr.evaluation.metricDocs.accuracy[field])).toBeInTheDocument();
    }
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: fr.evaluation.metricDocs.accuracy.title })).not.toBeInTheDocument();
    });

    expect(container.textContent).not.toContain('reports/eval');
    expect(container.textContent).not.toContain('predictions.jsonl');
    expect(container.textContent).not.toContain('results.json');
  });

  it('distingue zéro réel, non applicable, non évalué et données insuffisantes sans inventer de valeur', async () => {
    const insufficientDetail = JSON.parse(JSON.stringify(benchmarkDetailFixture));
    const balanced = insufficientDetail.presentation.metrics.find((metric) => metric.id === 'balanced_accuracy');
    Object.assign(balanced, {
      value: null,
      status: 'insufficient_data',
      reason_key: 'evaluation.reasons.not_persisted',
    });
    api.getBenchmarkReport.mockResolvedValueOnce(insufficientDetail);
    const first = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);
    await openDetail(first.container, 'codereviewer_cls');

    const balancedRow = first.container.querySelector('tbody tr[data-metric="balanced_accuracy"]');
    expect(balancedRow.textContent).toContain(fr.evaluation.valueNA);
    expect(balancedRow.textContent).toContain(fr.evaluation.statusValues.insufficient_data);
    expect(balancedRow.textContent).toContain(fr.evaluation.reasons.not_persisted);
    const macroRow = first.container.querySelector('tbody tr[data-metric="macro_f1"]');
    expect(macroRow.textContent).toContain(fr.evaluation.valueNA);
    expect(macroRow.textContent).toContain(fr.evaluation.statusValues.not_applicable);
    first.unmount();

    api.getBenchmarkReport.mockResolvedValueOnce(refDetailFixture);
    const second = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);
    await openDetail(second.container, 'codereviewer_ref_200');

    const refZero = second.container.querySelector('tbody tr[data-metric="valid_refinement_rate"]');
    expect(refZero.textContent).toContain(fr.evaluation.statusValues.measured_zero);
    expect(refZero.textContent).toContain('0 / 200');
    const functional = second.container.querySelector('tbody tr[data-metric="functional_validation"]');
    expect(functional.textContent).toContain(fr.evaluation.statusValues.not_evaluated);
    expect(functional.textContent).toContain(fr.evaluation.valueNA);
    expect(functional.textContent).toContain(fr.evaluation.reasons.no_functional_tests);
    expect(screen.getByText(EXACT_REF_WARNING)).toBeInTheDocument();
    second.unmount();

    api.getBenchmarkReport.mockResolvedValueOnce(swebenchResolutionDetailFixture);
    const third = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);
    await openDetail(third.container, 'swebench_resolution');
    expect(screen.getByText(EXACT_RESOLUTION_WARNING)).toBeInTheDocument();
    const resolutionStatus = third.container.querySelector('[data-metric="confirmed_resolution_status"]');
    expect(resolutionStatus.textContent).toContain(fr.evaluation.statusValues.not_evaluated);
    expect(resolutionStatus.textContent).toContain(fr.evaluation.reasons.harness_not_requested);
  });

  it('affiche titre, axes, légende, explication et interprétation pour tous les graphiques des six catégories', async () => {
    const fixtures = [
      [benchmarkDetailFixture, 'codereviewer_cls'],
      [msgDetailFixture, 'codereviewer_msg_200'],
      [refDetailFixture, 'codereviewer_ref_200'],
      [swebenchStaticDetailFixture, 'swebench_static'],
      [swebenchDiagnosisDetailFixture, 'swebench_diagnosis'],
      [swebenchResolutionDetailFixture, 'swebench_resolution'],
    ];
    let chartCount = 0;
    for (const [fixture, cardId] of fixtures) {
      api.getBenchmarkReport.mockResolvedValueOnce(fixture);
      const { container, unmount } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
      await screen.findByText(fr.evaluation.readOnlyNote);
      await openDetail(container, cardId);

      const charts = fixture.presentation.charts;
      const nodes = Array.from(container.querySelectorAll('[data-chart]'));
      expect(nodes).toHaveLength(charts.length);
      for (const chart of charts) {
        const node = container.querySelector(`[data-chart="${chart.id}"]`);
        expect(node).not.toBeNull();
        expect(node.textContent).toContain(lookup(fr, chart.title_key));
        expect(node.textContent).toContain(lookup(fr, chart.legend_key));
        expect(node.textContent).toContain(`${fr.evaluation.charts.explanation} : ${lookup(fr, chart.explanation_key)}`);
        expect(node.textContent).toContain(`${fr.evaluation.charts.interpretation} : ${lookup(fr, chart.interpretation_key)}`);
        expect(node.textContent).toContain(`${fr.evaluation.charts.xAxis} : ${lookup(fr, chart.x_label_key)}`);
        expect(node.textContent).toContain(`${fr.evaluation.charts.yAxis} : ${lookup(fr, chart.y_label_key)}`);
        chartCount += 1;
      }
      unmount();
    }
    expect(chartCount).toBeGreaterThanOrEqual(18);
  }, 20000);

  it('localise l’interface en arabe RTL et conserve les textes persistés historiques', async () => {
    await changeAppLanguage('ar');
    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });

    expect(await screen.findByText(ar.evaluation.title)).toBeInTheDocument();
    expect(screen.getByText(ar.evaluation.subtitle)).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('ar');
    expect(document.documentElement.dir).toBe('rtl');

    const clsCard = container.querySelector('[data-benchmark="codereviewer_cls_200"]');
    expect(clsCard.textContent).toContain(lookup(ar, 'evaluation.categories.cls.title'));
    expect(clsCard.textContent).toContain('F1 = 0.2286 ; exactitude = 0.4600');
    expect(clsCard.textContent).toContain(ar.evaluation.sampleCount.replace('{{count}}', '200'));
    const arabicDate = formatDate('2026-12-25T01:11:15+00:00', 'ar');
    expect(arabicDate).not.toBe(formatDate('2026-12-25T01:11:15+00:00', 'fr'));
    expect(clsCard.textContent).toContain(arabicDate);

    const card = container.querySelector('[data-benchmark="codereviewer_cls"]');
    fireEvent.click(within(card).getByRole('button', { name: new RegExp(ar.evaluation.viewDetails) }));
    expect(await screen.findByRole('heading', { level: 2, name: ar.evaluation.sections.presentation })).toBeInTheDocument();
    expect(screen.getByText(ar.reports.originalNote)).toBeInTheDocument();
    expect(screen.getByText('28839')).toBeInTheDocument();
    expect(screen.getAllByText('non').length).toBeGreaterThan(0);
    const arabicPercent = new Intl.NumberFormat('ar', { style: 'percent', maximumFractionDigits: 1 }).format(0.5);
    expect(container.textContent).toContain(arabicPercent);
    expect(container.textContent).not.toContain('reports/eval');
    expect(container.textContent).not.toContain('predictions.jsonl');
    await act(async () => {
      changeAppLanguage('fr');
    });
  });

  it('compare les évaluations avec avertissements, valeurs N/A et écart relatif non calculable', async () => {
    api.getBenchmarkComparison.mockResolvedValueOnce({
      compatible: true,
      reasons: [],
      warnings: [
        { code: 'evaluation.interpretations.compare_small_sample_warning', params: {}, formats: {} },
        { code: 'evaluation.reasons.relative_zero_reference', params: {}, formats: {} },
      ],
      left: {
        report_id: 'codereviewer_cls',
        scope: 'official',
        dataset: 'CodeReviewer — Diff Quality Estimation (CLS)',
        generated_at: '2026-12-25T03:15:00+00:00',
        sample_count: 5,
      },
      right: {
        report_id: 'codereviewer_cls_200',
        scope: 'official',
        dataset: 'CodeReviewer — Diff Quality Estimation (CLS)',
        generated_at: '2026-12-25T01:11:15+00:00',
        sample_count: 200,
      },
      rows: [
        {
          id: 'accuracy',
          label_key: 'evaluation.metrics.accuracy.name',
          format: 'percent',
          left: { value: 0, status: 'measured_zero', numerator: 0, denominator: 5 },
          right: { value: 0.46, status: 'measured', numerator: 92, denominator: 200 },
          absolute_gap: 0.46,
          relative_gap: null,
          note_key: 'evaluation.reasons.relative_zero_reference',
        },
        {
          id: 'macro_f1',
          label_key: 'evaluation.metrics.macro_f1.name',
          format: 'decimal',
          left: { value: null, status: 'not_applicable', numerator: null, denominator: null },
          right: { value: null, status: 'not_applicable', numerator: null, denominator: null },
          absolute_gap: null,
          relative_gap: null,
          note_key: 'evaluation.reasons.binary_only',
        },
      ],
    });

    const { container } = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    await screen.findByText(fr.evaluation.readOnlyNote);
    await openDetail(container, 'codereviewer_cls');

    fireEvent.change(screen.getByLabelText(fr.evaluation.comparison.select), {
      target: { value: 'codereviewer_cls_200' },
    });
    expect(await screen.findByText(fr.evaluation.interpretations.compare_small_sample_warning)).toBeInTheDocument();
    expect(screen.getAllByText(fr.evaluation.reasons.relative_zero_reference).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(fr.evaluation.comparison.left).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(fr.evaluation.comparison.right).length).toBeGreaterThanOrEqual(1);

    const comparisonTable = Array.from(container.querySelectorAll('#evaluation-section-results table'))
      .find((table) => table.textContent.includes(fr.evaluation.comparison.absoluteGap));
    expect(comparisonTable).toBeDefined();
    const rows = Array.from(comparisonTable.querySelectorAll('tbody tr'));
    expect(rows[0].textContent).toContain(fr.evaluation.metrics.accuracy.name);
    expect(rows[0].textContent).toContain(fr.evaluation.reasons.relative_zero_reference);
    expect(rows[0].textContent).toContain(fr.evaluation.valueNA);
    const macroRow = rows.find((row) => row.textContent.includes(fr.evaluation.metrics.macro_f1.name));
    expect(macroRow.textContent).toContain(fr.evaluation.valueNA);
    expect(macroRow.textContent).toContain(fr.evaluation.reasons.binary_only);
  });

  it('gère chargement, erreur avec réessai, accessibilité clavier et absence de chemins internes', async () => {
    let resolveBenchmarks;
    api.getBenchmarks.mockImplementationOnce(() => new Promise((resolve) => { resolveBenchmarks = resolve; }));
    const loadingView = renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    expect(screen.getByText(fr.common.loading)).toBeInTheDocument();
    await act(async () => {
      resolveBenchmarks(benchmarksFixture);
    });
    expect(await screen.findByText(EXACT_FR_TITLE)).toBeInTheDocument();
    const categoryButton = loadingView.container.querySelector('[data-category="cls"]');
    expect(categoryButton).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(categoryButton);
    expect(categoryButton).toHaveAttribute('aria-pressed', 'true');
    expect(loadingView.container.querySelector('[aria-labelledby="evaluation-cards-title"] .grid').className)
      .toContain('md:grid-cols-2');
    expect(loadingView.container.textContent).not.toMatch(/reports\/eval|predictions\.jsonl|results\.json|api_key|[A-Z]:\\/);
    loadingView.unmount();

    api.getBenchmarks.mockRejectedValueOnce(Object.assign(new Error('down'), { code: 'network', backendMessage: '' }));
    api.getBenchmarks.mockResolvedValueOnce(benchmarksFixture);
    renderWithRouter(<EvaluationPage />, { route: '/evaluation', path: '/evaluation' });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: fr.common.retry }));
    expect(await screen.findByText(EXACT_FR_TITLE)).toBeInTheDocument();
    await waitFor(() => expect(api.getBenchmarks).toHaveBeenCalledTimes(3));
  });

  it('conserve la parité des clés d’évaluation entre français, anglais et arabe', () => {
    for (const [label, root] of [['en', en], ['ar', ar]]) {
      const frEval = flatten(fr.evaluation).map(([key]) => key).sort();
      const otherEval = flatten(root.evaluation).map(([key]) => key).sort();
      expect(otherEval, `clés evaluation ${label}`).toEqual(frEval);
      for (const [key, value] of flatten(root.evaluation)) {
        expect(typeof value, `${label}.evaluation.${key}`).toBe('string');
        expect(value.trim().length, `${label}.evaluation.${key}`).toBeGreaterThan(0);
      }
    }
    expect(i18n.t('evaluation.title', { lng: 'fr' })).toBe(EXACT_FR_TITLE);
    expect(fr.evaluation.warnings.msgUnmatched).toBe(EXACT_MSG_WARNING);
  });
});
