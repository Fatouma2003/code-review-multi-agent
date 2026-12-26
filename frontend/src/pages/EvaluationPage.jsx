import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpDown,
  BarChart3,
  BookOpen,
  BookOpenCheck,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileCode2,
  FlaskConical,
  GitCompare,
  Info,
  Layers,
  MessageSquare,
  MinusCircle,
  RotateCcw,
  Search,
  ShieldAlert,
  Table2,
  Tags,
  Target,
  X,
  XCircle,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import {
  getBenchmarkComparison,
  getBenchmarkInstance,
  getBenchmarkReport,
  getBenchmarks,
  getErrorMessage,
} from '../services/api';
import { formatDate } from '../utils/format';

const CATEGORY_ORDER = [
  'ref',
  'msg',
  'cls',
  'swebench_static',
  'swebench_diagnosis',
  'swebench_resolution',
];

const CATEGORY_ICONS = {
  ref: FileCode2,
  msg: MessageSquare,
  cls: Tags,
  swebench_static: FlaskConical,
  swebench_diagnosis: Target,
  swebench_resolution: GitCompare,
};

const CATEGORY_FALLBACK = {
  ref: { title_key: 'evaluation.categories.ref.title', description_key: 'evaluation.categories.ref.description' },
  msg: { title_key: 'evaluation.categories.msg.title', description_key: 'evaluation.categories.msg.description' },
  cls: { title_key: 'evaluation.categories.cls.title', description_key: 'evaluation.categories.cls.description' },
  swebench_static: {
    title_key: 'evaluation.categories.swebench_static.title',
    description_key: 'evaluation.categories.swebench_static.description',
  },
  swebench_diagnosis: {
    title_key: 'evaluation.categories.swebench_diagnosis.title',
    description_key: 'evaluation.categories.swebench_diagnosis.description',
  },
  swebench_resolution: {
    title_key: 'evaluation.categories.swebench_resolution.title',
    description_key: 'evaluation.categories.swebench_resolution.description',
  },
};

const TASK_FALLBACK_CATEGORY = {
  ref: 'ref',
  msg: 'msg',
  cls: 'cls',
  swebench: 'swebench_static',
};

const SAMPLE_PAGE_SIZE = 10;

const STATUS_TONES = {
  measured: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  measured_zero: 'bg-slate-100 text-slate-700 ring-slate-200',
  not_applicable: 'bg-amber-50 text-amber-800 ring-amber-200',
  insufficient_data: 'bg-amber-50 text-amber-800 ring-amber-200',
  not_evaluated: 'bg-slate-100 text-slate-600 ring-slate-200',
  in_progress: 'bg-primary-50 text-primary-700 ring-primary-200',
  failed: 'bg-rose-50 text-rose-700 ring-rose-200',
  available: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  completed: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  succeeded: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  partial: 'bg-amber-50 text-amber-800 ring-amber-200',
  not_assessed_by_threshold: 'bg-slate-100 text-slate-600 ring-slate-200',
  satisfactory: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  insufficient: 'bg-amber-50 text-amber-800 ring-amber-200',
};

const CELL_TONES = {
  ok: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  true: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  flagged: 'bg-amber-50 text-amber-900 ring-amber-200',
  not_flagged: 'bg-slate-100 text-slate-600 ring-slate-200',
  localized: 'bg-amber-50 text-amber-900 ring-amber-200',
  not_localized: 'bg-slate-100 text-slate-600 ring-slate-200',
  hit: 'bg-amber-50 text-amber-900 ring-amber-200',
  miss: 'bg-slate-100 text-slate-600 ring-slate-200',
  applicable: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  valid: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  invalid: 'bg-rose-50 text-rose-800 ring-rose-200',
  judged: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  not_judged: 'bg-slate-100 text-slate-600 ring-slate-200',
  resolved_confirmed: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  resolution_not_confirmed: 'bg-amber-50 text-amber-900 ring-amber-200',
  patch_empty: 'bg-rose-50 text-rose-800 ring-rose-200',
  llm_error: 'bg-rose-50 text-rose-800 ring-rose-200',
  not_evaluated: 'bg-slate-100 text-slate-600 ring-slate-200',
  not_applicable: 'bg-slate-100 text-slate-600 ring-slate-200',
};

function categoryForLegacy(task) {
  return TASK_FALLBACK_CATEGORY[task] || 'swebench_static';
}

function formatNumber(value, format, language) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  const locale = language === 'ar' ? 'ar' : language;
  try {
    if (format === 'percent') {
      return new Intl.NumberFormat(locale, {
        style: 'percent',
        maximumFractionDigits: 1,
      }).format(Number(value));
    }
    if (format === 'count') {
      return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(Number(value));
    }
    return new Intl.NumberFormat(locale, { maximumFractionDigits: 3 }).format(Number(value));
  } catch {
    return String(value);
  }
}

function formatGap(value, format, language) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  const numeric = Number(value);
  const formatted = formatNumber(Math.abs(numeric), format, language);
  if (numeric > 0) return `+${formatted}`;
  if (numeric < 0) return `-${formatted}`;
  return formatted;
}

function statusLabel(t, status) {
  if (!status) return t('evaluation.statusValues.not_evaluated');
  return t(`evaluation.statusValues.${status}`, { defaultValue: status });
}

function resolveInterp(t, language, item) {
  if (!item) return '';
  if (typeof item === 'string') {
    const translated = t(item, { defaultValue: '' });
    return translated || item;
  }
  if (!item.code) return String(item.text || '');
  const formats = item.formats || {};
  const params = { ...(item.params || {}) };
  const formattedParams = {};
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined) continue;
    formattedParams[key] = formats[key] ? formatNumber(value, formats[key], language) : value;
  }
  const translated = t(item.code, { ...formattedParams, defaultValue: '' });
  return translated || item.code;
}

function InterpText({ item, language, t, className = '' }) {
  const text = resolveInterp(t, language, item);
  if (!text) return null;
  return <span className={className}>{text}</span>;
}

function InterpList({ items, language, t, emptyLabel, icon: Icon, tone = 'slate' }) {
  const list = Array.isArray(items) ? items : [];
  if (list.length === 0) {
    return emptyLabel ? <p className="text-sm text-slate-500">{emptyLabel}</p> : null;
  }
  const tones = {
    emerald: 'border-emerald-200 bg-emerald-50/60 text-emerald-950',
    amber: 'border-amber-200 bg-amber-50/70 text-amber-950',
    rose: 'border-rose-200 bg-rose-50/70 text-rose-950',
    slate: 'border-slate-200 bg-slate-50/70 text-slate-800',
    primary: 'border-primary-200 bg-primary-50/60 text-primary-950',
  };
  return (
    <ul className="space-y-2">
      {list.map((item, index) => (
        <li
          key={`${typeof item === 'string' ? item : item?.code || 'item'}-${index}`}
          className={`flex items-start gap-2 rounded-xl border px-3.5 py-2.5 text-sm leading-relaxed ${tones[tone] || tones.slate}`}
        >
          {Icon ? <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" /> : null}
          <InterpText item={item} language={language} t={t} />
        </li>
      ))}
    </ul>
  );
}

function Chip({ tone = 'slate', children, icon: Icon }) {
  return (
    <span className={`chip ring-1 ring-inset ${STATUS_TONES[tone] || STATUS_TONES.not_evaluated}`}>
      {Icon ? <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

function StatusChip({ status, t }) {
  const tone = STATUS_TONES[status] || 'bg-slate-100 text-slate-600 ring-slate-200';
  return (
    <span
      className={`chip ring-1 ring-inset ${tone}`}
      data-status={status}
      title={statusLabel(t, status)}
    >
      {statusLabel(t, status)}
    </span>
  );
}

function AxisBadges({ report, t }) {
  if (!report) return null;
  const performance = report.performance_status || 'not_assessed_by_threshold';
  const execution = report.execution_status || 'succeeded';
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Chip
        tone={report.dataset_available ? 'available' : 'not_evaluated'}
        icon={report.dataset_available ? CheckCircle2 : MinusCircle}
      >
        {report.dataset_available
          ? t('evaluation.badges.datasetAvailable')
          : t('evaluation.badges.datasetUnavailable')}
      </Chip>
      <Chip
        tone={report.evaluation_status || 'completed'}
        icon={report.evaluation_status === 'completed' ? CheckCircle2 : AlertTriangle}
      >
        {t(`evaluation.evaluationStatus.${report.evaluation_status || 'not_evaluated'}`, {
          defaultValue: statusLabel(t, report.evaluation_status),
        })}
      </Chip>
      <Chip
        tone={execution}
        icon={execution === 'succeeded' ? CheckCircle2 : execution === 'partial' ? AlertTriangle : Info}
      >
        {t(`evaluation.executionStatus.${execution}`, { defaultValue: statusLabel(t, execution) })}
      </Chip>
      {report.protocol_status === 'partial_protocol' ? (
        <Chip tone="partial" icon={AlertTriangle}>
          {t('evaluation.protocolStatus.partial_protocol')}
        </Chip>
      ) : null}
      <Chip
        tone={performance}
        icon={performance === 'satisfactory' ? CheckCircle2 : performance === 'insufficient' ? XCircle : Info}
      >
        {t(`evaluation.performanceStatus.${performance}`, { defaultValue: statusLabel(t, performance) })}
      </Chip>
    </div>
  );
}

function metricValueText(metric, language, t) {
  if (!metric) return '—';
  if (metric.value === null || metric.value === undefined) {
    return t('evaluation.valueNA');
  }
  return formatNumber(metric.value, metric.format || 'decimal', language);
}

function MetricMini({ metric, language, t }) {
  return (
    <div className="rounded-xl bg-slate-50 px-3 py-2">
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-[11px] font-bold uppercase tracking-wide text-slate-400">
          {t(metric.label_key, { defaultValue: metric.id })}
        </span>
        {metric.lower_bound ? (
          <span className="text-[10px] font-semibold uppercase text-amber-700">
            {t('evaluation.lowerBound')}
          </span>
        ) : null}
      </div>
      <div className="mt-0.5 flex items-center justify-between gap-2">
        <span className="truncate text-sm font-bold tabular-nums text-slate-900">
          {metricValueText(metric, language, t)}
        </span>
        <StatusChip status={metric.status} t={t} />
      </div>
    </div>
  );
}

function MetricDocBody({ docId, t }) {
  if (!docId) return <p className="text-sm text-slate-500">{t('evaluation.understanding.noDoc')}</p>;
  const title = t(`evaluation.metricDocs.${docId}.title`, { defaultValue: docId });
  const rows = [
    ['definition', 'definition'],
    ['objective', 'objective'],
    ['formula', 'formula'],
    ['example', 'example'],
    ['high', 'high'],
    ['low', 'low'],
    ['limits', 'limits'],
  ];
  return (
    <div className="space-y-3">
      <h4 className="text-sm font-bold text-slate-900">{title}</h4>
      <dl className="space-y-2">
        {rows.map(([labelKey, field]) => {
          const value = t(`evaluation.metricDocs.${docId}.${field}`, { defaultValue: '' });
          if (!value) return null;
          return (
            <div key={field} className="rounded-xl bg-slate-50 px-3 py-2">
              <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
                {t(`evaluation.docLabels.${labelKey}`)}
              </dt>
              <dd className="mt-1 text-xs leading-relaxed text-slate-700">{value}</dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

function MetricDocDialog({ docId, onClose, t }) {
  useEffect(() => {
    const onKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  if (!docId) return null;
  const title = t(`evaluation.metricDocs.${docId}.title`, { defaultValue: docId });
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
      role="presentation"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="max-h-[85vh] w-full max-w-xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wide text-primary-600">
              {t('evaluation.understanding.dialogTitle')}
            </p>
            <h3 className="mt-1 text-base font-bold text-slate-900">{title}</h3>
          </div>
          <button type="button" onClick={onClose} className="btn-secondary !px-2 !py-1" aria-label={t('evaluation.close')}>
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="mt-4">
          <MetricDocBody docId={docId} t={t} />
        </div>
      </div>
    </div>
  );
}

function MetricCard({ metric, language, t, onInfo }) {
  const label = t(metric.label_key, { defaultValue: metric.id });
  const reason = metric.reason_key ? t(metric.reason_key, { defaultValue: '' }) : '';
  const formula = metric.formula_key ? t(metric.formula_key, { defaultValue: '' }) : '';
  const caveat = metric.caveat_key ? t(metric.caveat_key, { defaultValue: '' }) : '';
  const hasFraction = metric.numerator !== null && metric.numerator !== undefined
    && metric.denominator !== null && metric.denominator !== undefined;
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4" data-metric={metric.id}>
      <div className="flex items-start justify-between gap-2">
        <h4 className="text-sm font-bold leading-snug text-slate-900">{label}</h4>
        <div className="flex shrink-0 items-center gap-1">
          <StatusChip status={metric.status} t={t} />
          {metric.doc_id ? (
            <button
              type="button"
              onClick={() => onInfo(metric.doc_id)}
              className="rounded-full p-1 text-primary-600 hover:bg-primary-50 focus:outline-none focus:ring-2 focus:ring-primary-300"
              aria-label={`${t('evaluation.understanding.moreInfo')} : ${label}`}
            >
              <Info className="h-4 w-4" aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>
      <p className="mt-2 text-2xl font-extrabold tabular-nums text-slate-900">
        {metricValueText(metric, language, t)}
      </p>
      {metric.confidence_interval ? (
        <p className="mt-1 text-[11px] font-semibold text-slate-500">
          {t('evaluation.confidenceInterval', {
            low: formatNumber(metric.confidence_interval.low, metric.format, language),
            high: formatNumber(metric.confidence_interval.high, metric.format, language),
          })}
        </p>
      ) : null}
      {metric.lower_bound ? (
        <p className="mt-1 text-[11px] font-semibold text-amber-700">{t('evaluation.lowerBoundNote')}</p>
      ) : null}
      {metric.value === null || metric.value === undefined ? (
        <p className="mt-2 rounded-lg bg-slate-50 px-2.5 py-2 text-xs leading-relaxed text-slate-600">
          {reason || statusLabel(t, metric.status)}
        </p>
      ) : null}
      {hasFraction ? (
        <p className="mt-2 text-[11px] text-slate-500">
          {t('evaluation.numeratorDenominator', {
            numerator: formatNumber(metric.numerator, 'count', language),
            denominator: formatNumber(metric.denominator, 'count', language),
          })}
        </p>
      ) : null}
      {formula ? <p className="mt-1 text-[11px] leading-relaxed text-slate-500">{formula}</p> : null}
      {caveat ? (
        <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] leading-relaxed text-amber-900">
          {caveat}
        </p>
      ) : null}
    </article>
  );
}

function MetricsTable({ metrics, language, t, onInfo }) {
  const list = Array.isArray(metrics) ? metrics : [];
  if (list.length === 0) return null;
  return (
    <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full text-start text-xs">
        <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
          <tr>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.metric')}</th>
            <th scope="col" className="min-w-[200px] px-3 py-2 text-start font-bold">{t('evaluation.table.definition')}</th>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.value')}</th>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.unit')}</th>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.status')}</th>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.numeratorDenominator')}</th>
            <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">{t('evaluation.table.formula')}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {list.map((metric) => {
            const label = t(metric.label_key, { defaultValue: metric.id });
            const hasFraction = metric.numerator !== null && metric.numerator !== undefined
              && metric.denominator !== null && metric.denominator !== undefined;
            const reason = metric.reason_key ? t(metric.reason_key, { defaultValue: '' }) : '';
            const formula = metric.formula_key ? t(metric.formula_key, { defaultValue: '' }) : '';
            const definition = metric.definition_key ? t(metric.definition_key, { defaultValue: '' }) : '';
            const unit = metric.unit ? t(`evaluation.units.${metric.unit}`, { defaultValue: metric.unit }) : '';
            return (
              <tr key={metric.id} data-metric={metric.id} className="align-top hover:bg-slate-50/70">
                <td className="px-3 py-2 font-semibold text-slate-800">
                  <div className="flex items-center gap-1.5">
                    <span>{label}</span>
                    {metric.doc_id ? (
                      <button
                        type="button"
                        onClick={() => onInfo(metric.doc_id)}
                        className="rounded-full p-0.5 text-primary-600 hover:bg-primary-50"
                        aria-label={`${t('evaluation.understanding.moreInfo')} : ${label}`}
                      >
                        <Info className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                  {metric.lower_bound ? (
                    <span className="mt-0.5 block text-[10px] font-semibold text-amber-700">
                      {t('evaluation.lowerBoundNote')}
                    </span>
                  ) : null}
                </td>
                <td className="min-w-[200px] px-3 py-2 text-[11px] leading-relaxed text-slate-500">
                  {definition || '—'}
                </td>
                <td className="whitespace-nowrap px-3 py-2 font-bold tabular-nums text-slate-900">
                  {metricValueText(metric, language, t)}
                  {metric.value === null || metric.value === undefined ? (
                    <span className="mt-0.5 block max-w-xs whitespace-normal text-[10px] font-normal text-slate-500">
                      {reason}
                    </span>
                  ) : null}
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-slate-600">
                  {unit || '—'}
                </td>
                <td className="whitespace-nowrap px-3 py-2">
                  <StatusChip status={metric.status} t={t} />
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-slate-600">
                  {hasFraction
                    ? `${formatNumber(metric.numerator, 'count', language)} / ${formatNumber(metric.denominator, 'count', language)}`
                    : '—'}
                </td>
                <td className="min-w-[220px] px-3 py-2 text-[11px] leading-relaxed text-slate-500">
                  {formula || '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function BarChart({ chart, language, t }) {
  const items = Array.isArray(chart.items) ? chart.items : [];
  const signed = chart.type === 'signed_bar';
  const numericValues = items
    .map((item) => item.value)
    .filter((value) => typeof value === 'number' && Number.isFinite(value));
  const ratioChart = items.some((item) => item.format === 'percent' || item.format === 'decimal');
  const maxAbs = signed
    ? Math.max(Math.abs(Number(chart.min ?? -1)), Math.abs(Number(chart.max ?? 1)), 1)
    : ratioChart
      ? Math.max(1, ...numericValues.map((value) => Math.abs(value)))
      : Math.max(1, ...numericValues);
  return (
    <div className="mt-4 space-y-3" role="list" aria-label={t(chart.title_key, { defaultValue: chart.id })}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
        <span>{t(chart.y_label_key || 'evaluation.charts.metric')}</span>
        <span>{t(chart.x_label_key || 'evaluation.charts.ratio')}</span>
      </div>
      {items.map((item) => {
        const label = t(item.label_key, { defaultValue: item.id });
        const numeric = typeof item.value === 'number' && Number.isFinite(item.value);
        const format = item.format || (ratioChart ? 'percent' : 'count');
        const width = numeric
          ? Math.min(100, Math.max(0, (Math.abs(item.value) / maxAbs) * 100))
          : 0;
        return (
          <div key={item.id} role="listitem" className="grid gap-1.5 sm:grid-cols-[minmax(150px,230px)_1fr_auto] sm:items-center sm:gap-3">
            <div className="text-xs font-semibold text-slate-700">{label}</div>
            <div className="relative h-4 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
              {signed ? (
                <>
                  <span className="absolute inset-y-0 left-1/2 w-px bg-slate-400" />
                  {numeric && item.value !== 0 ? (
                    <span
                      className={`absolute inset-y-0 ${item.value >= 0 ? 'rounded-e-full bg-primary-500' : 'rounded-s-full bg-rose-500'}`}
                      style={{
                        left: item.value >= 0 ? '50%' : undefined,
                        right: item.value < 0 ? '50%' : undefined,
                        width: `${Math.min(50, Math.abs(item.value) / maxAbs * 50)}%`,
                      }}
                    />
                  ) : null}
                </>
              ) : numeric ? (
                <span
                  className={`absolute inset-y-0 start-0 rounded-full ${item.status === 'measured_zero' ? 'bg-slate-300' : 'bg-primary-500'}`}
                  style={{ width: `${width}%` }}
                />
              ) : null}
            </div>
            <div className="flex items-center gap-2 text-xs tabular-nums text-slate-800">
              <span className="font-bold">{numeric ? formatNumber(item.value, format, language) : t('evaluation.valueNA')}</span>
              {item.numerator !== null && item.numerator !== undefined
                && item.denominator !== null && item.denominator !== undefined ? (
                  <span className="text-[10px] text-slate-500">
                    ({formatNumber(item.numerator, 'count', language)}/{formatNumber(item.denominator, 'count', language)})
                  </span>
                ) : null}
              {item.status ? <StatusChip status={item.status} t={t} /> : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ConfusionMatrix({ chart, language, t }) {
  const columns = Array.isArray(chart.columns) ? chart.columns : [];
  const rows = Array.isArray(chart.rows) ? chart.rows : [];
  return (
    <div className="mt-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
        <span>{t('evaluation.charts.xAxis')} : {t(chart.x_label_key)}</span>
        <span>{t('evaluation.charts.yAxis')} : {t(chart.y_label_key)}</span>
      </div>
      <div className="overflow-x-auto rounded-xl border border-slate-200">
        <table className="w-full text-xs" aria-label={t(chart.title_key)}>
          <thead className="bg-slate-50 text-[11px] text-slate-600">
            <tr>
              <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.charts.predictedClass')}</th>
              {columns.map((column) => (
                <th key={column.id} scope="col" className="px-3 py-2 text-center font-bold">
                  {t(column.label_key, { defaultValue: column.id })}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((row) => (
              <tr key={row.id}>
                <th scope="row" className="px-3 py-2 text-start font-semibold text-slate-700">
                  {t(row.label_key, { defaultValue: row.id })}
                </th>
                {(row.cells || []).map((cell) => {
                  const tone = cell.tone === 'correct'
                    ? 'bg-emerald-50 text-emerald-900 ring-emerald-200'
                    : 'bg-rose-50 text-rose-900 ring-rose-200';
                  return (
                    <td key={cell.id} className="px-2 py-2 text-center">
                      <div className={`rounded-xl px-3 py-2 ring-1 ring-inset ${tone}`}>
                        <div className="text-[10px] font-bold uppercase tracking-wide opacity-70">
                          {t(cell.label_key, { defaultValue: cell.id })}
                        </div>
                        <div className="text-lg font-extrabold tabular-nums">
                          {formatNumber(cell.value, 'count', language)}
                        </div>
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PipelineChart({ chart, language, t }) {
  const steps = Array.isArray(chart.steps) ? chart.steps : [];
  return (
    <ol className="mt-4 space-y-2">
      {steps.map((step) => {
        const hasCount = typeof step.count === 'number' && !Number.isNaN(step.count);
        const hasDenom = typeof step.denominator === 'number' && step.denominator > 0;
        const ratio = hasCount && hasDenom ? Math.min(100, Math.max(0, (step.count / step.denominator) * 100)) : 0;
        return (
          <li key={step.id} className="rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-700">
                {t(step.label_key, { defaultValue: step.id })}
              </span>
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold tabular-nums text-slate-900">
                  {hasCount
                    ? `${formatNumber(step.count, 'count', language)}${hasDenom ? ` / ${formatNumber(step.denominator, 'count', language)}` : ''}`
                    : t('evaluation.valueNA')}
                </span>
                {step.status ? <StatusChip status={step.status} t={t} /> : null}
              </div>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200" aria-hidden="true">
              <span
                className={`block h-2 rounded-full ${step.status === 'not_evaluated' ? 'bg-slate-300' : 'bg-primary-500'}`}
                style={{ width: `${ratio}%` }}
              />
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function StatusGrid({ chart, t }) {
  const columns = Array.isArray(chart.columns) ? chart.columns : [];
  const rows = Array.isArray(chart.rows) ? chart.rows : [];
  const cellLabel = (value) => t(`evaluation.cellValues.${value}`, { defaultValue: String(value) });
  return (
    <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full text-xs">
        <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
          <tr>
            <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.charts.instance')}</th>
            {columns.map((column) => (
              <th key={column.id} scope="col" className="px-3 py-2 text-start font-bold">
                {t(column.label_key, { defaultValue: column.id })}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((row) => (
            <tr key={row.id}>
              <th scope="row" className="tech px-3 py-2 text-start font-semibold text-slate-700" dir="ltr">
                {row.id}
              </th>
              {columns.map((column) => {
                const cell = (row.cells || []).find((item) => item.id === column.id);
                const value = cell?.value ?? 'not_evaluated';
                return (
                  <td key={column.id} className="px-3 py-1.5">
                    <span
                      className={`chip ring-1 ring-inset ${CELL_TONES[value] || 'bg-slate-100 text-slate-600 ring-slate-200'}`}
                      title={cellLabel(value)}
                    >
                      {cellLabel(value)}
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TableChart({ chart, language, t }) {
  const columns = Array.isArray(chart.columns) ? chart.columns : [];
  const rows = Array.isArray(chart.rows) ? chart.rows : [];
  const translateCategory = (value) =>
    t(`evaluation.msgCategories.${value}`, { defaultValue: String(value ?? '—') });
  return (
    <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full text-xs">
        <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
          <tr>
            {columns.map((column) => (
              <th key={column.id} scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">
                {t(column.label_key, { defaultValue: column.id })}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((row, index) => (
            <tr key={`${row.category || index}`}>
              {columns.map((column) => {
                const value = row[column.id];
                let display = '—';
                if (value !== null && value !== undefined) {
                  display = column.format
                    ? formatNumber(value, column.format, language)
                    : translateCategory(value);
                }
                return (
                  <td key={column.id} className="whitespace-nowrap px-3 py-2 text-slate-700">
                    {display}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ChartBlock({ chart, language, t }) {
  const title = t(chart.title_key, { defaultValue: chart.id });
  const description = t(chart.description_key, { defaultValue: '' });
  const legend = chart.legend_key ? t(chart.legend_key, { defaultValue: '' }) : '';
  const explanation = t(chart.explanation_key || '', { defaultValue: '' });
  const interpretation = t(chart.interpretation_key || '', { defaultValue: '' });
  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5" data-chart={chart.id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-sm font-bold text-slate-900">{title}</h4>
          {description ? <p className="mt-1 text-xs leading-relaxed text-slate-500">{description}</p> : null}
        </div>
        <StatusChip status={chart.status || 'not_evaluated'} t={t} />
      </div>
      {chart.x_label_key || chart.y_label_key ? (
        <p className="mt-2 text-[11px] text-slate-400">
          {chart.x_label_key ? `${t('evaluation.charts.xAxis')} : ${t(chart.x_label_key)}` : ''}
          {chart.x_label_key && chart.y_label_key ? ' · ' : ''}
          {chart.y_label_key ? `${t('evaluation.charts.yAxis')} : ${t(chart.y_label_key)}` : ''}
        </p>
      ) : null}
      {chart.type === 'confusion_matrix' ? (
        <ConfusionMatrix chart={chart} language={language} t={t} />
      ) : chart.type === 'pipeline' ? (
        <PipelineChart chart={chart} language={language} t={t} />
      ) : chart.type === 'status_grid' ? (
        <StatusGrid chart={chart} t={t} />
      ) : chart.type === 'table' ? (
        <TableChart chart={chart} language={language} t={t} />
      ) : (
        <BarChart chart={chart} language={language} t={t} />
      )}
      {legend ? (
        <p className="mt-3 text-[11px] text-slate-500">
          <span className="font-semibold text-slate-600">{t('evaluation.charts.legend')} :</span> {legend}
        </p>
      ) : null}
      {explanation ? (
        <p className="mt-3 rounded-xl bg-slate-50 px-3.5 py-2.5 text-xs leading-relaxed text-slate-700">
          <span className="font-semibold text-slate-800">{t('evaluation.charts.explanation')} :</span> {explanation}
        </p>
      ) : null}
      {interpretation ? (
        <p className="mt-2 rounded-xl border border-primary-100 bg-primary-50/60 px-3.5 py-2.5 text-xs leading-relaxed text-primary-950">
          <span className="font-semibold">{t('evaluation.charts.interpretation')} :</span> {interpretation}
        </p>
      ) : null}
    </article>
  );
}

function normalizeLegacyPresentation(view, reportId) {
  const categoryId = categoryForLegacy(view.task);
  const fallback = CATEGORY_FALLBACK[categoryId];
  const records = Number(view.records || 0);
  const legacySamples = Array.isArray(view.samples) ? view.samples : [];
  const columns = Array.isArray(view.sample_columns)
    ? view.sample_columns
        .map((entry) => {
          if (Array.isArray(entry) && entry.length >= 2) return { id: entry[0], label: String(entry[1]) };
          return null;
        })
        .filter(Boolean)
    : [];
  return {
    schema_version: 'legacy',
    category: {
      id: categoryId,
      title_key: fallback.title_key,
      description_key: fallback.description_key,
      dataset: view.title,
      agent: null,
      agent_key: 'evaluation.agents.not_declared',
      agent_params: {},
      sample_count: records,
      sample_assessment: { level: 'low', count: records },
      report_id: view.report_id || reportId,
      scope: 'official',
      generated_at: view.generated_at,
      evidence_key: 'evaluation.evidence.low',
    },
    report: {
      id: view.report_id || reportId,
      scope: 'official',
      status: view.status,
      evaluation_status: view.status === 'ok' ? 'completed' : 'failed',
      execution_status: view.status === 'ok' ? 'succeeded' : 'not_evaluated',
      protocol_status: 'complete',
      performance_status: 'not_assessed_by_threshold',
      dataset_available: records > 0 || legacySamples.length > 0,
      generated_at: view.generated_at,
      sample_count: records,
    },
    main_metrics: [],
    metrics: [],
    charts: [],
    analysis: {
      summary: null,
      strengths: [],
      improvements: [],
      anomalies: [],
      limits: (Array.isArray(view.limitations) ? view.limitations : []).map((text) => ({ code: '', text: String(text) })),
      missing_data: [],
      confidence: {
        level: 'low',
        label_key: 'evaluation.confidence.level.low',
        reasons: [],
      },
    },
    samples: {
      kind: view.sample_kind === 'instance' ? 'instance' : 'sample',
      columns,
      rows: legacySamples.map((sample, index) => ({ ...sample, index })),
      total: legacySamples.length,
    },
    comparison: { category: categoryId, protocol_key: null, metric_ids: [], sample_count: records, generated_at: view.generated_at },
  };
}

function categoryDefsFromData(data) {
  const defs = data?.category_defs || {};
  return CATEGORY_ORDER.map((id) => ({
    id,
    title_key: defs[id]?.title_key || CATEGORY_FALLBACK[id].title_key,
    description_key: defs[id]?.description_key || CATEGORY_FALLBACK[id].description_key,
    objective_key: defs[id]?.objective_key || '',
    dataset: defs[id]?.dataset || '',
    protocol_key: defs[id]?.protocol_key || '',
  }));
}

function resolveCard(card, categoryDefs, t) {
  const cat = card.category || {};
  const categoryId = card.category_id || cat.id || categoryForLegacy(card.task);
  const def = categoryDefs[categoryId] || CATEGORY_FALLBACK[categoryId] || CATEGORY_FALLBACK.swebench_static;
  const reportStatus = card.report_status || {
    dataset_available: (card.records || 0) > 0,
    evaluation_status: card.status === 'ok' ? 'completed' : card.status === 'error' ? 'failed' : 'not_evaluated',
    execution_status: card.status === 'ok' ? 'succeeded' : 'not_evaluated',
    protocol_status: 'complete',
    performance_status: 'not_assessed_by_threshold',
    sample_count: card.records || 0,
    generated_at: card.generated_at,
    scope: card.scope || 'official',
  };
  const agentKey = cat.agent_key || (!cat.agent ? 'evaluation.agents.not_declared' : null);
  const agentLabel = cat.agent
    || (agentKey ? t(agentKey, { ...(cat.agent_params || {}), defaultValue: cat.agent_key || '' }) : '');
  return {
    ...card,
    categoryId,
    titleKey: def.title_key,
    descriptionKey: def.description_key,
    datasetName: card.dataset || cat.dataset || def.dataset || card.title || '',
    sampleCount: reportStatus.sample_count ?? card.records ?? 0,
    mainMetrics: Array.isArray(card.main_metrics) ? card.main_metrics : [],
    reportStatus,
    protocolKey: card.protocol_key || cat.protocol_key || def.protocol_key || '',
    agentValue: cat.agent || cat.agent_key || '',
    agentLabel: agentLabel || t('evaluation.agents.not_declared'),
    categoryTitle: t(def.title_key, { defaultValue: categoryId }),
    categoryDescription: t(def.description_key, { defaultValue: '' }),
  };
}

function BenchmarkCard({ card, onOpen, categoryDefs, t, language }) {
  const resolved = resolveCard(card, categoryDefs, t);
  const Icon = CATEGORY_ICONS[resolved.categoryId] || FlaskConical;
  const keyValues = Array.isArray(card.key_values) ? card.key_values : [];
  return (
    <article className="card flex h-full flex-col p-5" data-benchmark={card.report_id} data-category-id={resolved.categoryId}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600 ring-1 ring-primary-100">
              <Icon className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-bold leading-snug text-slate-900">
                {resolved.categoryTitle}
              </h3>
              <p className="truncate text-xs text-slate-500">{resolved.datasetName}</p>
            </div>
          </div>
          {card.report_id ? (
            <p className="tech mt-1.5 truncate text-[11px] text-slate-500" dir="ltr">{card.report_id}</p>
          ) : null}
        </div>
      </div>

      <p className="mt-3 text-xs leading-relaxed text-slate-600">{resolved.categoryDescription}</p>
      {card.summary ? <p className="mt-2 text-sm leading-relaxed text-slate-700">{card.summary}</p> : null}

      <div className="mt-3">
        <AxisBadges report={resolved.reportStatus} t={t} />
      </div>

      {resolved.mainMetrics.length > 0 ? (
        <dl className="mt-4 grid gap-2 sm:grid-cols-2">
          {resolved.mainMetrics.slice(0, 4).map((metric) => (
            <MetricMini key={metric.id} metric={metric} language={language} t={t} />
          ))}
        </dl>
      ) : keyValues.length > 0 ? (
        <dl className="mt-4 grid gap-2 sm:grid-cols-2">
          {keyValues.slice(0, 4).map((entry, index) => {
            const [label, value] = Array.isArray(entry)
              ? entry
              : [entry?.label ?? '', entry?.value ?? ''];
            return (
              <div key={`${label}-${index}`} className="rounded-xl bg-slate-50 px-3 py-2">
                <dt className="truncate text-[10px] font-bold uppercase tracking-wide text-slate-400">{label}</dt>
                <dd className="mt-0.5 truncate text-sm font-bold tabular-nums text-slate-800">{value}</dd>
              </div>
            );
          })}
        </dl>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
        <span>{t('evaluation.sampleCount', { count: resolved.sampleCount })}</span>
        <span className="truncate">{t('evaluation.agentLabel')} : {resolved.agentLabel}</span>
        {card.generated_at ? (
          <span className="flex items-center gap-1">
            <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" />
            {formatDate(card.generated_at, language)}
          </span>
        ) : null}
      </div>

      <div className="mt-4 flex flex-1 items-end">
        <button type="button" onClick={() => onOpen(card)} className="btn-primary w-full !py-2 text-xs">
          {t('evaluation.viewDetails')}
          <ChevronRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
        </button>
      </div>
    </article>
  );
}

function CategoryNav({ categories, activeCategory, onSelect, t, language }) {
  return (
    <section aria-labelledby="evaluation-categories-title">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="evaluation-categories-title" className="flex items-center gap-2 text-base font-extrabold text-slate-900">
          <Layers className="h-4 w-4 text-primary-600" aria-hidden="true" />
          {t('evaluation.categoriesTitle')}
        </h2>
        <button
          type="button"
          onClick={() => onSelect('all')}
          className={`chip ring-1 ring-inset ${activeCategory === 'all' ? 'bg-primary-600 text-white ring-primary-600' : 'bg-white text-slate-600 ring-slate-200'}`}
        >
          {t('evaluation.allCategories')}
        </button>
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {categories.map((category) => {
          const Icon = CATEGORY_ICONS[category.id] || FlaskConical;
          const active = activeCategory === category.id;
          const latestMetrics = Array.isArray(category.latest_main_metrics)
            ? category.latest_main_metrics.slice(0, 2)
            : [];
          return (
            <button
              key={category.id}
              type="button"
              onClick={() => onSelect(category.id)}
              data-category={category.id}
              aria-pressed={active}
              className={`rounded-2xl border p-4 text-start transition ${
                active
                  ? 'border-primary-400 bg-primary-50/70 shadow-soft'
                  : 'border-slate-200 bg-white/80 hover:border-primary-200 hover:bg-primary-50/30'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-white text-primary-600 ring-1 ring-slate-200">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <h3 className="text-sm font-bold leading-snug text-slate-900">
                      {t(category.title_key, { defaultValue: category.id })}
                    </h3>
                    <p className="text-[11px] text-slate-500">{t(category.description_key, { defaultValue: '' })}</p>
                  </div>
                </div>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-bold tabular-nums text-slate-700">
                  {category.report_count ?? 0}
                </span>
              </div>
              <p className="mt-2 text-[11px] text-slate-500">
                {t('evaluation.reportCount', { count: category.report_count ?? 0 })}
                {category.latest_generated_at
                  ? ` · ${t('evaluation.lastEvaluation')} ${formatDate(category.latest_generated_at, language)}`
                  : ` · ${t('evaluation.noEvaluation')}`}
              </p>
              {latestMetrics.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {latestMetrics.map((metric) => (
                    <span key={metric.id} className="chip bg-white text-slate-600 ring-1 ring-inset ring-slate-200">
                      {t(metric.label_key, { defaultValue: metric.id })} : {metricValueText(metric, language, t)}
                    </span>
                  ))}
                </div>
              ) : null}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function GlobalStats({ stats, language, t }) {
  const totalCategories = stats.categories_total || CATEGORY_ORDER.length;
  const items = [
    ['available', stats.available ?? 0],
    ['completed', stats.completed ?? 0],
    ['not_evaluated', stats.not_evaluated ?? 0],
    ['failed', stats.failed ?? 0],
    ['in_progress', stats.in_progress ?? 0],
    ['categories', `${stats.categories_evaluated ?? 0} / ${totalCategories}`],
    ['last', stats.last_evaluation_at ? formatDate(stats.last_evaluation_at, language) : t('evaluation.valueNA')],
  ];
  return (
    <section aria-labelledby="evaluation-stats-title" className="rounded-2xl border border-slate-200 bg-white/80 p-4 sm:p-5">
      <h2 id="evaluation-stats-title" className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
        <BarChart3 className="h-4 w-4 text-primary-600" aria-hidden="true" />
        {t('evaluation.statsTitle')}
      </h2>
      <dl className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {items.map(([key, value]) => (
          <div key={key} className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              {t(`evaluation.stats.${key}`)}
            </dt>
            <dd className="mt-0.5 truncate text-sm font-bold tabular-nums text-slate-900" title={String(value)}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{t('evaluation.statsSourceNote')}</p>
    </section>
  );
}

function BenchmarkDetail({ task, reportId, onBack, onSelectReport, categoryDefs }) {
  const { t } = useTranslation();
  const { language, rtl } = useLanguage();
  const [view, setView] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [docId, setDocId] = useState(null);
  const [samplePage, setSamplePage] = useState(1);
  const [sampleDetail, setSampleDetail] = useState(null);
  const [sampleDetailLoading, setSampleDetailLoading] = useState(false);
  const [sampleDetailError, setSampleDetailError] = useState('');
  const [compareReportId, setCompareReportId] = useState('');
  const [comparison, setComparison] = useState(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareError, setCompareError] = useState('');

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError('');
      try {
        const payload = await getBenchmarkReport(task, reportId, language);
        if (active) setView(payload);
      } catch (err) {
        if (active) {
          setError(getErrorMessage(err, t));
          setView(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [task, reportId, language, t, reloadKey]);

  useEffect(() => {
    setSamplePage(1);
    setSampleDetail(null);
    setDocId(null);
    setCompareReportId('');
    setComparison(null);
    setCompareError('');
  }, [task, reportId]);

  useEffect(() => {
    if (!compareReportId) {
      setComparison(null);
      setCompareError('');
      setCompareLoading(false);
      return undefined;
    }
    let active = true;
    (async () => {
      setCompareLoading(true);
      setCompareError('');
      try {
        const payload = await getBenchmarkComparison(task, reportId, compareReportId, language);
        if (active) setComparison(payload);
      } catch (err) {
        if (active) {
          setComparison(null);
          setCompareError(getErrorMessage(err, t));
        }
      } finally {
        if (active) setCompareLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [task, reportId, compareReportId, language, t]);

  const closeSampleDetail = useCallback(() => {
    setSampleDetail(null);
    setSampleDetailError('');
    setSampleDetailLoading(false);
  }, []);

  const sampleDetailOpen = sampleDetailLoading || Boolean(sampleDetailError) || Boolean(sampleDetail);

  useEffect(() => {
    if (!sampleDetailOpen) return undefined;
    const onKey = (event) => {
      if (event.key === 'Escape') closeSampleDetail();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sampleDetailOpen, closeSampleDetail]);

  const retry = useCallback(() => setReloadKey((value) => value + 1), []);

  const openSampleDetail = useCallback(async (index) => {
    setSampleDetailLoading(true);
    setSampleDetailError('');
    try {
      const detail = await getBenchmarkInstance(task, reportId, index, language);
      setSampleDetail(detail);
    } catch (err) {
      setSampleDetailError(getErrorMessage(err, t));
    } finally {
      setSampleDetailLoading(false);
    }
  }, [task, reportId, language, t]);

  if (loading && !view) return <LoadingState />;
  if (error && !view) {
    return (
      <div className="space-y-4">
        <button type="button" onClick={onBack} className="btn-secondary">
          <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
          {t('evaluation.backToOverview')}
        </button>
        <ErrorBanner message={error} onRetry={retry} />
      </div>
    );
  }
  if (!view) return null;

  const presentation = view.presentation || normalizeLegacyPresentation(view, reportId);
  const category = presentation.category || {};
  const report = presentation.report || {};
  const analysis = presentation.analysis || {};
  const metrics = Array.isArray(presentation.metrics) ? presentation.metrics : [];
  const mainMetrics = Array.isArray(presentation.main_metrics) ? presentation.main_metrics : [];
  const charts = Array.isArray(presentation.charts) ? presentation.charts : [];
  const samplesData = presentation.samples || normalizeLegacyPresentation(view, reportId).samples;
  const sampleRows = Array.isArray(samplesData?.rows) ? samplesData.rows : [];
  const sampleColumns = Array.isArray(samplesData?.columns) ? samplesData.columns : [];
  const totalPages = Math.max(1, Math.ceil(sampleRows.length / SAMPLE_PAGE_SIZE));
  const safePage = Math.min(samplePage, totalPages);
  const visibleRows = sampleRows.slice((safePage - 1) * SAMPLE_PAGE_SIZE, safePage * SAMPLE_PAGE_SIZE);
  const reports = Array.isArray(view.reports) ? view.reports : [];
  const summaryValues = Array.isArray(view.summary_values) ? view.summary_values : [];
  const plainItems = Array.isArray(view.plain_items) ? view.plain_items : [];
  const metaSummary = Array.isArray(view.meta_summary) ? view.meta_summary : [];
  const legacyLimitations = Array.isArray(view.limitations) ? view.limitations : [];
  const categoryId = category.id || categoryForLegacy(task);
  const def = categoryDefs.find((item) => item.id === categoryId) || CATEGORY_FALLBACK[categoryId] || CATEGORY_FALLBACK.swebench_static;
  const title = t(category.title_key || def.title_key, { defaultValue: categoryId });
  const agentText = category.agent
    || (category.agent_key
      ? t(category.agent_key, { ...(category.agent_params || {}), defaultValue: category.agent_key })
      : t('evaluation.agents.not_declared'));
  const confidence = analysis.confidence || { level: 'low', label_key: 'evaluation.confidence.level.low', reasons: [] };
  const docIds = Array.from(new Set(metrics.map((metric) => metric.doc_id).filter(Boolean)));
  const compareCandidates = reports.filter((item) => {
    if (item.report_id === reportId) return false;
    if (item.category_id && item.category_id !== categoryId) return false;
    if (item.protocol_key && category.protocol_key && item.protocol_key !== category.protocol_key) return false;
    return true;
  });
  const sectionIds = [
    ['presentation', 'evaluation.sections.presentation'],
    ['results', 'evaluation.sections.results'],
    ['visualizations', 'evaluation.sections.visualizations'],
    ['understanding', 'evaluation.sections.understanding'],
    ['analysis', 'evaluation.sections.analysis'],
    ['traceability', 'evaluation.sections.traceability'],
  ];

  return (
    <div className="space-y-5" dir={rtl ? 'rtl' : 'ltr'}>
      <PageHeader
        title={title}
        subtitle={`${category.dataset || def.dataset || view.title || ''}${reportId ? ` · ${reportId}` : ''}`}
        actions={
          <button type="button" onClick={onBack} className="btn-secondary">
            <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
            {t('evaluation.backToOverview')}
          </button>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={retry} /> : null}

      <nav aria-label={t('evaluation.sectionNav')} className="flex flex-wrap gap-2 rounded-2xl border border-slate-200 bg-white/80 p-3">
        {sectionIds.map(([id, key]) => (
          <a
            key={id}
            href={`#evaluation-section-${id}`}
            className="chip bg-slate-50 text-slate-700 ring-1 ring-inset ring-slate-200 hover:bg-primary-50 hover:text-primary-800"
          >
            {t(key)}
          </a>
        ))}
      </nav>

      <section id="evaluation-section-presentation" className="card p-5 sm:p-6" aria-labelledby="eval-presentation-title">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="eval-presentation-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
              <BookOpen className="h-4 w-4 text-primary-600" aria-hidden="true" />
              {t('evaluation.sections.presentation')}
            </h2>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-700">
              {t(category.description_key || def.description_key, { defaultValue: '' })}
            </p>
            {category.objective_key ? (
              <p className="mt-1.5 max-w-3xl text-xs leading-relaxed text-slate-500">
                {t(category.objective_key, { defaultValue: '' })}
              </p>
            ) : null}
          </div>
          {reports.length > 1 ? (
            <label className="flex shrink-0 flex-col gap-1 text-xs font-semibold text-slate-500">
              {t('evaluation.reportSelector')}
              <select
                value={reportId}
                onChange={(event) => onSelectReport(event.target.value)}
                className="field-input !w-auto !py-1.5 !text-xs"
              >
                {reports.map((item) => (
                  <option key={item.report_id} value={item.report_id}>
                    {item.report_id}{typeof item.records === 'number' ? ` · ${item.records}` : ''}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>

        <div className="mt-4">
          <AxisBadges report={report} t={t} />
        </div>

        {view.error ? (
          <p className="mt-4 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            {String(view.error)}
          </p>
        ) : null}

        <dl className="mt-4 grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.dataset')}</dt>
            <dd className="mt-1 font-semibold text-slate-800">{category.dataset || def.dataset || '—'}</dd>
          </div>
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.agent')}</dt>
            <dd className="mt-1 font-semibold text-slate-800">{agentText}</dd>
          </div>
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.scope')}</dt>
            <dd className="mt-1 font-semibold text-slate-800">{t(`evaluation.scope.${category.scope || 'official'}`)}</dd>
          </div>
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.sampleCount')}</dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {category.sample_count ?? report.sample_count ?? view.records ?? 0}
              {' · '}
              {t(category.evidence_key || 'evaluation.evidence.low', { defaultValue: '' })}
            </dd>
          </div>
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.generatedAt')}</dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {category.generated_at ? formatDate(category.generated_at, language) : '—'}
            </dd>
          </div>
          <div className="rounded-xl bg-slate-50 px-3 py-2">
            <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">{t('evaluation.presentation.reportId')}</dt>
            <dd className="tech mt-1 truncate font-semibold text-slate-800" dir="ltr">{report.id || reportId}</dd>
          </div>
        </dl>
        {language !== 'fr' ? (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs leading-relaxed text-amber-900">
            {t('reports.originalNote')}
          </p>
        ) : null}
      </section>

      <section id="evaluation-section-results" className="card p-5 sm:p-6" aria-labelledby="eval-results-title">
        <h2 id="eval-results-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
          <Target className="h-4 w-4 text-primary-600" aria-hidden="true" />
          {t('evaluation.sections.results')}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.resultsIntro')}</p>

        {mainMetrics.length > 0 ? (
          <>
            <h3 className="mt-4 text-xs font-bold uppercase tracking-wide text-slate-500">{t('evaluation.keyFigures')}</h3>
            <div className="mt-2 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {mainMetrics.map((metric) => (
                <MetricCard key={metric.id} metric={metric} language={language} t={t} onInfo={setDocId} />
              ))}
            </div>
          </>
        ) : summaryValues.length > 0 ? (
          <>
            <h3 className="mt-4 text-xs font-bold uppercase tracking-wide text-slate-500">{t('evaluation.keyFigures')}</h3>
            <dl className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {summaryValues.map((entry, index) => {
                const [label, value] = Array.isArray(entry) ? entry : [entry?.label, entry?.value];
                return (
                  <div key={`${label}-${index}`} className="rounded-xl border border-primary-100 bg-primary-50/40 px-3.5 py-3">
                    <dt className="text-[11px] font-bold uppercase tracking-wide text-primary-700/80">{label}</dt>
                    <dd className="mt-1 break-words text-sm font-bold tabular-nums text-slate-900">{value}</dd>
                  </div>
                );
              })}
            </dl>
          </>
        ) : null}

        {metrics.length > 0 ? (
          <>
            <h3 className="mt-5 text-xs font-bold uppercase tracking-wide text-slate-500">{t('evaluation.allMetrics')}</h3>
            <MetricsTable metrics={metrics} language={language} t={t} onInfo={setDocId} />
          </>
        ) : null}

        <div className="mt-6 rounded-2xl border border-slate-200 bg-slate-50/60 p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <GitCompare className="h-4 w-4 text-primary-600" aria-hidden="true" />
            {t('evaluation.comparison.title')}
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.comparison.help')}</p>
          {compareCandidates.length > 0 ? (
            <label className="mt-3 flex max-w-md flex-col gap-1 text-xs font-semibold text-slate-600">
              {t('evaluation.comparison.select')}
              <select
                value={compareReportId}
                onChange={(event) => setCompareReportId(event.target.value)}
                className="field-input !py-1.5 !text-xs"
              >
                <option value="">{t('evaluation.comparison.none')}</option>
                {compareCandidates.map((item) => (
                  <option key={item.report_id} value={item.report_id}>
                    {item.report_id}{typeof item.records === 'number' ? ` · ${item.records}` : ''}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p className="mt-2 text-xs text-slate-500">{t('evaluation.comparison.noCompatible')}</p>
          )}
          {compareLoading ? <p className="mt-3 text-xs text-slate-500">{t('evaluation.comparison.loading')}</p> : null}
          {compareError ? <p className="mt-3 text-xs text-rose-700">{compareError}</p> : null}
          {comparison && !comparison.compatible ? (
            <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5">
              <p className="text-xs font-bold text-amber-900">{t('evaluation.comparison.disabled')}</p>
              <div className="mt-2">
                <InterpList items={comparison.reasons} language={language} t={t} tone="amber" />
              </div>
            </div>
          ) : null}
          {comparison && comparison.compatible ? (
            <div className="mt-3 space-y-3">
              <div className="grid gap-2 text-xs sm:grid-cols-2">
                {[comparison.left, comparison.right].map((side, index) => (
                  <div key={index} className="rounded-xl bg-white px-3 py-2 ring-1 ring-slate-200">
                    <p className="font-bold text-slate-800">{index === 0 ? t('evaluation.comparison.left') : t('evaluation.comparison.right')}</p>
                    <p className="tech mt-0.5 truncate text-[11px] text-slate-500" dir="ltr">{side?.report_id}</p>
                    <p className="mt-1 text-[11px] text-slate-600">
                      {t('evaluation.comparison.sampleCount')} : {formatNumber(side?.sample_count ?? 0, 'count', language)}
                      {' · '}
                      {side?.generated_at ? formatDate(side.generated_at, language) : '—'}
                    </p>
                  </div>
                ))}
              </div>
              {Array.isArray(comparison.warnings) && comparison.warnings.length > 0 ? (
                <InterpList items={comparison.warnings} language={language} t={t} tone="amber" icon={AlertTriangle} />
              ) : null}
              {Array.isArray(comparison.reasons) && comparison.reasons.length > 0 ? (
                <InterpList items={comparison.reasons} language={language} t={t} tone="slate" icon={Info} />
              ) : null}
              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
                <table className="w-full text-xs">
                  <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.table.metric')}</th>
                      <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.comparison.left')}</th>
                      <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.comparison.right')}</th>
                      <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.comparison.absoluteGap')}</th>
                      <th scope="col" className="px-3 py-2 text-start font-bold">{t('evaluation.comparison.relativeGap')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(comparison.rows || []).map((row) => (
                      <tr key={row.id} className="align-top">
                        <td className="px-3 py-2 font-semibold text-slate-800">
                          {t(row.label_key, { defaultValue: row.id })}
                          {row.note_key ? (
                            <span className="mt-0.5 block text-[10px] font-normal text-slate-500">
                              {t(row.note_key, { defaultValue: '' })}
                            </span>
                          ) : null}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums text-slate-700">
                          {row.left?.value === null || row.left?.value === undefined
                            ? t('evaluation.valueNA')
                            : formatNumber(row.left.value, row.format, language)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums text-slate-700">
                          {row.right?.value === null || row.right?.value === undefined
                            ? t('evaluation.valueNA')
                            : formatNumber(row.right.value, row.format, language)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums text-slate-700">
                          {formatGap(row.absolute_gap, row.format, language)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums text-slate-700">
                          {row.relative_gap === null || row.relative_gap === undefined
                            ? t('evaluation.valueNA')
                            : formatGap(row.relative_gap, 'percent', language)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </div>
      </section>

      <section id="evaluation-section-visualizations" className="card p-5 sm:p-6" aria-labelledby="eval-viz-title">
        <h2 id="eval-viz-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
          <BarChart3 className="h-4 w-4 text-primary-600" aria-hidden="true" />
          {t('evaluation.sections.visualizations')}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.visualizationsIntro')}</p>
        {charts.length > 0 ? (
          <div className="mt-4 grid gap-4 xl:grid-cols-2">
            {charts.map((chart) => (
              <ChartBlock key={chart.id} chart={chart} language={language} t={t} />
            ))}
          </div>
        ) : (
          <p className="mt-3 text-sm text-slate-500">{t('evaluation.noCharts')}</p>
        )}
      </section>

      <section id="evaluation-section-understanding" className="card p-5 sm:p-6" aria-labelledby="eval-understanding-title">
        <h2 id="eval-understanding-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
          <BookOpenCheck className="h-4 w-4 text-primary-600" aria-hidden="true" />
          {t('evaluation.sections.understanding')}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.understanding.intro')}</p>
        {docIds.length > 0 ? (
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {docIds.map((id) => (
              <details key={id} className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5">
                <summary className="cursor-pointer text-sm font-bold text-slate-800">
                  {t(`evaluation.metricDocs.${id}.title`, { defaultValue: id })}
                </summary>
                <div className="mt-3">
                  <MetricDocBody docId={id} t={t} />
                </div>
              </details>
            ))}
          </div>
        ) : null}
        {plainItems.length > 0 ? (
          <div className="mt-4">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">{t('evaluation.plainReading')}</h3>
            <p className="mt-1 text-[11px] text-slate-500">{t('evaluation.persistedTextNote')}</p>
            <dl className="mt-2 space-y-2">
              {plainItems.map((item, index) => (
                <div key={`${item.label}-${index}`} className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
                  <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">{item.label}</dt>
                  <dd className="mt-1 text-sm leading-relaxed text-slate-700">{item.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}
        {metaSummary.length > 0 ? (
          <details className="mt-4 rounded-xl border border-slate-200 bg-white p-3.5">
            <summary className="cursor-pointer text-sm font-bold text-slate-800">{t('evaluation.technicalMetadata')}</summary>
            <dl className="mt-3 grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
              {metaSummary.map((item, index) => (
                <div key={`${item.label}-${index}`} className="flex gap-2 border-b border-slate-100 py-1.5">
                  <dt className="shrink-0 font-semibold text-slate-500">{item.label} :</dt>
                  <dd className="min-w-0 break-words text-slate-700">{item.value}</dd>
                </div>
              ))}
            </dl>
          </details>
        ) : null}
      </section>

      <section id="evaluation-section-analysis" className="card p-5 sm:p-6" aria-labelledby="eval-analysis-title">
        <h2 id="eval-analysis-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
          <ShieldAlert className="h-4 w-4 text-amber-600" aria-hidden="true" />
          {t('evaluation.sections.analysis')}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.analysisIntro')}</p>

        {categoryId === 'ref' ? (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-relaxed text-amber-950">
            {t('evaluation.warnings.refSyntax')}
          </p>
        ) : null}
        {categoryId === 'msg' ? (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-relaxed text-amber-950">
            {t('evaluation.warnings.msgUnmatched')}
          </p>
        ) : null}
        {categoryId === 'swebench_resolution' ? (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-relaxed text-amber-950">
            {t('evaluation.warnings.resolutionValidNotResolution')}
          </p>
        ) : null}
        {task === 'swebench' ? (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-relaxed text-amber-900">
            {t('evaluation.swebenchReminder')}
          </p>
        ) : null}

        {analysis.summary ? (
          <div className="mt-4 rounded-xl border border-primary-100 bg-primary-50/60 px-4 py-3 text-sm leading-relaxed text-primary-950">
            <InterpText item={analysis.summary} language={language} t={t} />
          </div>
        ) : null}

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Chip
            tone={confidence.level === 'high' ? 'satisfactory' : confidence.level === 'medium' ? 'not_applicable' : 'partial'}
            icon={confidence.level === 'high' ? CheckCircle2 : Info}
          >
            {t('evaluation.confidence.title', { defaultValue: 'Confiance' })} : {t(confidence.label_key, { defaultValue: confidence.level })}
          </Chip>
          {Array.isArray(confidence.reasons) && confidence.reasons.length > 0 ? (
            <span className="text-xs text-slate-600">
              <InterpText item={confidence.reasons[0]} language={language} t={t} />
            </span>
          ) : null}
        </div>
        {Array.isArray(confidence.reasons) && confidence.reasons.length > 1 ? (
          <div className="mt-2">
            <InterpList items={confidence.reasons.slice(1)} language={language} t={t} tone="slate" />
          </div>
        ) : null}

        <div className="mt-5 grid gap-5 lg:grid-cols-2">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-emerald-800">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              {t('evaluation.analysis.strengths')}
            </h3>
            <div className="mt-2">
              <InterpList items={analysis.strengths} language={language} t={t} tone="emerald" emptyLabel={t('evaluation.analysis.noStrengths')} />
            </div>
          </div>
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-amber-800">
              <AlertTriangle className="h-4 w-4" aria-hidden="true" />
              {t('evaluation.analysis.improvements')}
            </h3>
            <div className="mt-2">
              <InterpList items={analysis.improvements} language={language} t={t} tone="amber" emptyLabel={t('evaluation.analysis.noImprovements')} />
            </div>
          </div>
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-rose-800">
              <XCircle className="h-4 w-4" aria-hidden="true" />
              {t('evaluation.analysis.anomalies')}
            </h3>
            <div className="mt-2">
              <InterpList items={analysis.anomalies} language={language} t={t} tone="rose" emptyLabel={t('evaluation.analysis.noAnomalies')} />
            </div>
          </div>
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-800">
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              {t('evaluation.limitations')}
            </h3>
            <div className="mt-2">
              <InterpList
                items={Array.isArray(analysis.limits) && analysis.limits.length > 0 ? analysis.limits : legacyLimitations.map((text) => ({ code: '', text: String(text) }))}
                language={language}
                t={t}
                tone="slate"
                emptyLabel={t('evaluation.noLimitations')}
              />
            </div>
          </div>
        </div>
        {Array.isArray(analysis.missing_data) && analysis.missing_data.length > 0 ? (
          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
            <span className="font-bold text-slate-700">{t('evaluation.analysis.missingData')} :</span>{' '}
            {analysis.missing_data
              .map((item) => `${t(item.label_key, { defaultValue: item.metric_id })} (${t(item.reason_key || 'evaluation.valueNA', { defaultValue: statusLabel(t, item.status) })})`)
              .join(' · ')}
          </div>
        ) : null}
      </section>

      <section id="evaluation-section-traceability" className="card p-5 sm:p-6" aria-labelledby="eval-trace-title">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="eval-trace-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
            <Table2 className="h-4 w-4 text-primary-600" aria-hidden="true" />
            {t('evaluation.sections.traceability')}
            <span className="text-xs font-semibold text-slate-500">({sampleRows.length})</span>
          </h2>
          {sampleRows.length > 0 ? (
            <span className="text-xs text-slate-500">
              {t('evaluation.showingSamples', {
                shown: visibleRows.length,
                total: sampleRows.length,
              })}
            </span>
          ) : null}
        </div>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{t('evaluation.traceabilityIntro')}</p>
        {sampleRows.length > 0 && sampleColumns.length > 0 ? (
          <>
            <div className="mt-3 overflow-x-auto rounded-xl border border-slate-200">
              <table className="w-full text-start text-xs">
                <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                  <tr>
                    {sampleColumns.map((column) => (
                      <th key={column.id} scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">
                        {column.label_key ? t(column.label_key, { defaultValue: column.label || column.id }) : (column.label || column.id)}
                      </th>
                    ))}
                    <th scope="col" className="whitespace-nowrap px-3 py-2 text-start font-bold">
                      {t('evaluation.table.detail')}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visibleRows.map((sample) => {
                    const rowIndex = sample.index;
                    return (
                      <tr key={sample.sample_id ?? sample.instance_id ?? rowIndex} className="hover:bg-slate-50/70">
                        {sampleColumns.map((column) => {
                          const value = sample[column.id];
                          return (
                            <td key={column.id} className="whitespace-nowrap px-3 py-2 text-slate-700">
                              {value === undefined || value === null || value === '' ? '—' : String(value)}
                            </td>
                          );
                        })}
                        <td className="whitespace-nowrap px-3 py-2">
                          <button
                            type="button"
                            onClick={() => openSampleDetail(rowIndex)}
                            className="btn-secondary !px-2 !py-1 text-[11px]"
                          >
                            {t('evaluation.table.viewDetail')}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
              <span>{t('evaluation.pagination.page', { page: safePage, total: totalPages })}</span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSamplePage((page) => Math.max(1, page - 1))}
                  disabled={safePage <= 1}
                  className="btn-secondary !px-2 !py-1 text-xs disabled:opacity-40"
                  aria-label={t('evaluation.pagination.previous')}
                >
                  <ChevronLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
                  {t('evaluation.pagination.previous')}
                </button>
                <button
                  type="button"
                  onClick={() => setSamplePage((page) => Math.min(totalPages, page + 1))}
                  disabled={safePage >= totalPages}
                  className="btn-secondary !px-2 !py-1 text-xs disabled:opacity-40"
                  aria-label={t('evaluation.pagination.next')}
                >
                  {t('evaluation.pagination.next')}
                  <ChevronRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
                </button>
              </div>
            </div>
          </>
        ) : (
          <p className="mt-3 text-sm text-slate-500">{t('evaluation.noSamples')}</p>
        )}
        <p className="mt-3 text-xs leading-relaxed text-slate-500">{t('evaluation.viewRawNote')}</p>
      </section>

      {sampleDetailOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4" role="presentation" onClick={closeSampleDetail}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t('evaluation.instanceDetailTitle')}
            className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-base font-bold text-slate-900">{t('evaluation.instanceDetailTitle')}</h3>
              <button type="button" onClick={closeSampleDetail} className="btn-secondary !px-2 !py-1" aria-label={t('evaluation.close')}>
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            {sampleDetailLoading ? <p className="mt-3 text-sm text-slate-500" aria-live="polite">{t('evaluation.loadingInstance')}</p> : null}
            {sampleDetailError ? <p className="mt-3 text-sm text-rose-700">{sampleDetailError}</p> : null}
            {sampleDetail ? (
              <div className="mt-3 space-y-3">
                {sampleDetail.sample_id ? (
                  <p className="tech text-xs text-slate-600" dir="ltr">{sampleDetail.sample_id}</p>
                ) : null}
                {Array.isArray(sampleDetail.detail?.fields) ? (
                  <dl className="space-y-1.5 text-xs">
                    {sampleDetail.detail.fields.map((field, index) => (
                      <div key={`${field.key}-${index}`} className="flex gap-2 border-b border-slate-100 py-1">
                        <dt className="shrink-0 font-semibold text-slate-500">{field.key} :</dt>
                        <dd className="min-w-0 break-words text-slate-700">{field.value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : null}
                {Array.isArray(sampleDetail.detail?.tables)
                  ? sampleDetail.detail.tables.map((table) => (
                      <div key={table.key} className="overflow-x-auto rounded-xl border border-slate-200">
                        <table className="w-full text-xs">
                          <thead className="bg-slate-50">
                            <tr>
                              {table.columns.map((column) => (
                                <th key={column} scope="col" className="px-2 py-1.5 text-start font-bold text-slate-500">{column}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {table.rows.map((row, rowIndex) => (
                              <tr key={rowIndex}>
                                {table.columns.map((column) => (
                                  <td key={column} className="px-2 py-1.5 text-slate-700">{String(row[column] ?? '—')}</td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ))
                  : null}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {docId ? <MetricDocDialog docId={docId} onClose={() => setDocId(null)} t={t} /> : null}
    </div>
  );
}

export default function EvaluationPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  usePageTitle(t('evaluation.title'));

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [selected, setSelected] = useState(null);
  const [filters, setFilters] = useState({
    category: 'all',
    agent: 'all',
    dataset: 'all',
    status: 'all',
    period: 'all',
    search: '',
    sort: 'date_desc',
  });

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError('');
      try {
        const payload = await getBenchmarks(language);
        if (active) setData(payload);
      } catch (err) {
        if (active) {
          setError(getErrorMessage(err, t));
          setData(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [language, t, reloadKey]);

  const retry = useCallback(() => setReloadKey((value) => value + 1), []);
  const cards = useMemo(() => (Array.isArray(data?.cards) ? data.cards : []), [data]);
  const errors = useMemo(() => (Array.isArray(data?.errors) ? data.errors : []), [data]);
  const categoryDefs = useMemo(() => categoryDefsFromData(data), [data]);
  const resolvedCards = useMemo(
    () => cards.map((card) => resolveCard(card, categoryDefs, t)),
    [cards, categoryDefs, t],
  );

  const categorySummaries = useMemo(() => {
    if (Array.isArray(data?.categories) && data.categories.length > 0) return data.categories;
    return categoryDefs.map((def) => {
      const items = resolvedCards.filter((card) => card.categoryId === def.id);
      const latest = items[0];
      return {
        ...def,
        report_count: items.length,
        report_ids: items.map((card) => card.report_id),
        latest_report_id: latest?.report_id || null,
        latest_generated_at: latest?.generated_at || null,
        latest_main_metrics: latest?.mainMetrics?.slice(0, 2) || [],
      };
    });
  }, [data, categoryDefs, resolvedCards]);

  const globalStats = useMemo(() => {
    if (data?.global_stats) return data.global_stats;
    const generated = resolvedCards.map((card) => card.generated_at).filter(Boolean).sort();
    return {
      available: cards.length + errors.length,
      completed: cards.length,
      not_evaluated: 0,
      failed: errors.length,
      in_progress: 0,
      last_evaluation_at: generated.length ? generated[generated.length - 1] : null,
      categories_evaluated: new Set(resolvedCards.map((card) => card.categoryId)).size,
      categories_total: CATEGORY_ORDER.length,
    };
  }, [data, resolvedCards, cards.length, errors.length]);

  const filterOptions = useMemo(() => {
    const agents = new Map();
    const datasets = new Map();
    resolvedCards.forEach((card) => {
      if (card.agentValue) agents.set(card.agentValue, card.agentLabel);
      if (card.datasetName) datasets.set(card.datasetName, card.datasetName);
    });
    return {
      agents: Array.from(agents.entries()).map(([value, label]) => ({ value, label })),
      datasets: Array.from(datasets.entries()).map(([value, label]) => ({ value, label })),
    };
  }, [resolvedCards]);

  const filteredBeforeSort = useMemo(() => {
    const now = Date.now();
    const periodDays = { 7: 7, 30: 30, 90: 90, 365: 365 };
    const query = filters.search.trim().toLowerCase();
    return resolvedCards.filter((card) => {
      if (filters.category !== 'all' && card.categoryId !== filters.category) return false;
      if (filters.agent !== 'all' && card.agentValue !== filters.agent) return false;
      if (filters.dataset !== 'all' && card.datasetName !== filters.dataset) return false;
      if (filters.status !== 'all') {
        const statuses = [
          card.reportStatus.evaluation_status,
          card.reportStatus.execution_status,
          card.reportStatus.protocol_status,
          card.reportStatus.performance_status,
        ].filter(Boolean);
        if (!statuses.includes(filters.status)) return false;
      }
      if (filters.period !== 'all') {
        const days = periodDays[filters.period];
        const timestamp = Date.parse(card.generated_at || '');
        if (!days || Number.isNaN(timestamp)) return false;
        if (now - timestamp > days * 86400000) return false;
      }
      if (query) {
        const haystack = [
          card.report_id,
          card.title,
          card.datasetName,
          card.categoryTitle,
          card.categoryDescription,
          card.agentLabel,
          card.summary,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });
  }, [resolvedCards, filters]);

  const canSortPerformance = useMemo(() => {
    if (filteredBeforeSort.length < 2) return false;
    const first = filteredBeforeSort[0];
    return filteredBeforeSort.every(
      (card) => card.categoryId === first.categoryId && card.protocolKey === first.protocolKey
        && card.mainMetrics?.some((metric) => typeof metric.value === 'number'),
    );
  }, [filteredBeforeSort]);

  const effectiveSort = filters.sort === 'performance' && !canSortPerformance ? 'date_desc' : filters.sort;
  const filteredCards = useMemo(() => {
    const list = [...filteredBeforeSort];
    const time = (card) => Date.parse(card.generated_at || '') || 0;
    if (effectiveSort === 'date_asc') list.sort((a, b) => time(a) - time(b));
    else if (effectiveSort === 'sample_desc') list.sort((a, b) => (b.sampleCount || 0) - (a.sampleCount || 0));
    else if (effectiveSort === 'sample_asc') list.sort((a, b) => (a.sampleCount || 0) - (b.sampleCount || 0));
    else if (effectiveSort === 'performance') {
      const value = (card) => {
        const numeric = (card.mainMetrics || []).filter((metric) => typeof metric.value === 'number');
        return numeric.length ? numeric[0].value : -Infinity;
      };
      list.sort((a, b) => value(b) - value(a));
    } else list.sort((a, b) => time(b) - time(a));
    return list;
  }, [filteredBeforeSort, effectiveSort]);

  const resetFilters = () => setFilters({
    category: 'all', agent: 'all', dataset: 'all', status: 'all', period: 'all', search: '', sort: 'date_desc',
  });
  const setFilter = (key, value) => setFilters((current) => ({ ...current, [key]: value }));

  if (selected) {
    return (
      <BenchmarkDetail
        task={selected.task}
        reportId={selected.reportId}
        categoryDefs={categoryDefs}
        onBack={() => setSelected(null)}
        onSelectReport={(nextReportId) =>
          setSelected((current) => (current ? { ...current, reportId: nextReportId } : current))
        }
      />
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('evaluation.title')}
        subtitle={t('evaluation.subtitle')}
        actions={
          <span className="chip bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
            {t('evaluation.readOnlyNote')}
          </span>
        }
      />

      <section className="rounded-2xl border border-primary-100 bg-primary-50/50 px-4 py-4 text-sm leading-relaxed text-primary-950 sm:px-5">
        <p>{t('evaluation.intro')}</p>
        <p className="mt-2 text-xs leading-relaxed text-primary-900/80">{t('evaluation.separateNote')}</p>
        <p className="mt-1 text-xs leading-relaxed text-primary-900/80">{t('evaluation.noCombinedScore')}</p>
        <p className="mt-1 text-xs leading-relaxed text-primary-900/80">{t('evaluation.methodNote')}</p>
      </section>

      {error ? <ErrorBanner message={error} onRetry={retry} /> : null}
      {loading && !data ? <LoadingState /> : null}

      {!loading && data && cards.length === 0 && errors.length === 0 ? (
        <EmptyState icon={FlaskConical} title={t('evaluation.emptyTitle')} text={t('evaluation.emptyText')} />
      ) : null}

      {data && (cards.length > 0 || errors.length > 0) ? (
        <div className="space-y-5">
          <GlobalStats stats={globalStats} language={language} t={t} />

          <CategoryNav
            categories={categorySummaries}
            activeCategory={filters.category}
            onSelect={(category) => setFilter('category', category)}
            t={t}
            language={language}
          />

          <section className="rounded-2xl border border-slate-200 bg-white/80 p-4" aria-labelledby="evaluation-filters-title">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="evaluation-filters-title" className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
                <Search className="h-4 w-4 text-primary-600" aria-hidden="true" />
                {t('evaluation.filters.title')}
              </h2>
              <button type="button" onClick={resetFilters} className="btn-secondary !px-2.5 !py-1.5 text-xs">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                {t('evaluation.filters.reset')}
              </button>
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600 sm:col-span-2">
                {t('evaluation.filters.search')}
                <div className="relative">
                  <Search className="pointer-events-none absolute start-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden="true" />
                  <input
                    type="search"
                    value={filters.search}
                    onChange={(event) => setFilter('search', event.target.value)}
                    placeholder={t('evaluation.filters.searchPlaceholder')}
                    className="field-input !ps-8 !py-1.5 !text-xs"
                    aria-label={t('evaluation.filters.search')}
                  />
                </div>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600">
                {t('evaluation.filters.agent')}
                <select value={filters.agent} onChange={(event) => setFilter('agent', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="all">{t('evaluation.filters.all')}</option>
                  {filterOptions.agents.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600">
                {t('evaluation.filters.dataset')}
                <select value={filters.dataset} onChange={(event) => setFilter('dataset', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="all">{t('evaluation.filters.all')}</option>
                  {filterOptions.datasets.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600">
                {t('evaluation.filters.status')}
                <select value={filters.status} onChange={(event) => setFilter('status', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="all">{t('evaluation.filters.all')}</option>
                  <option value="completed">{t('evaluation.evaluationStatus.completed')}</option>
                  <option value="partial_protocol">{t('evaluation.protocolStatus.partial_protocol')}</option>
                  <option value="not_evaluated">{t('evaluation.evaluationStatus.not_evaluated')}</option>
                  <option value="in_progress">{t('evaluation.evaluationStatus.in_progress')}</option>
                  <option value="failed">{t('evaluation.evaluationStatus.failed')}</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600">
                {t('evaluation.filters.period')}
                <select value={filters.period} onChange={(event) => setFilter('period', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="all">{t('evaluation.filters.periodAll')}</option>
                  <option value="7">{t('evaluation.filters.period7')}</option>
                  <option value="30">{t('evaluation.filters.period30')}</option>
                  <option value="90">{t('evaluation.filters.period90')}</option>
                  <option value="365">{t('evaluation.filters.period365')}</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600 sm:col-span-2 lg:col-span-2">
                <span className="flex items-center gap-1">
                  <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('evaluation.filters.sort')}
                </span>
                <select value={effectiveSort} onChange={(event) => setFilter('sort', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="date_desc">{t('evaluation.filters.sortDateDesc')}</option>
                  <option value="date_asc">{t('evaluation.filters.sortDateAsc')}</option>
                  <option value="sample_desc">{t('evaluation.filters.sortSampleDesc')}</option>
                  <option value="sample_asc">{t('evaluation.filters.sortSampleAsc')}</option>
                  <option value="performance" disabled={!canSortPerformance}>
                    {t('evaluation.filters.sortPerformance')}
                    {!canSortPerformance ? ` (${t('evaluation.filters.sortPerformanceUnavailable')})` : ''}
                  </option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-[11px] font-semibold text-slate-600">
                {t('evaluation.filters.category')}
                <select value={filters.category} onChange={(event) => setFilter('category', event.target.value)} className="field-input !py-1.5 !text-xs">
                  <option value="all">{t('evaluation.allCategories')}</option>
                  {categorySummaries.map((category) => (
                    <option key={category.id} value={category.id}>
                      {t(category.title_key, { defaultValue: category.id })}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <p className="mt-2 text-[11px] text-slate-500" aria-live="polite">
              {t('evaluation.filters.resultCount', { count: filteredCards.length })}
            </p>
          </section>

          {errors.length > 0 ? (
            <section className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900">
              <h2 className="font-bold">{t('evaluation.errorsTitle')}</h2>
              <ul className="mt-2 list-disc space-y-1 ps-5">
                {errors.map((entry, index) => (
                  <li key={`${entry.report_id || 'error'}-${index}`}>
                    <span className="tech" dir="ltr">{entry.report_id || t('evaluation.unknownReport')}</span> : {entry.error || t('evaluation.unreadableReport')}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {filteredCards.length > 0 ? (
            <section aria-labelledby="evaluation-cards-title">
              <h2 id="evaluation-cards-title" className="mb-3 text-base font-extrabold text-slate-900">
                {t('evaluation.cardsTitle')}
                <span className="ms-2 text-xs font-semibold text-slate-500">({filteredCards.length})</span>
              </h2>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {filteredCards.map((card) => (
                  <BenchmarkCard
                    key={`${card.task}-${card.report_id}`}
                    card={card}
                    categoryDefs={categoryDefs}
                    t={t}
                    language={language}
                    onOpen={(selectedCard) =>
                      setSelected({ task: selectedCard.task, reportId: selectedCard.report_id })
                    }
                  />
                ))}
              </div>
            </section>
          ) : (
            <div className="rounded-2xl border border-slate-200 bg-white/70 px-4 py-8 text-center text-sm text-slate-500">
              {t('evaluation.noFilteredResults')}
            </div>
          )}
        </div>
      ) : null}

      <p className="flex items-start gap-2 rounded-2xl border border-slate-200 bg-white/70 px-4 py-3 text-xs leading-relaxed text-slate-500">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {data?.note || t('evaluation.separateNote')}
        {language !== 'fr' ? ` ${t('reports.originalNote')}` : ''}
      </p>
    </div>
  );
}
