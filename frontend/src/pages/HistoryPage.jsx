import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FileText,
  Filter,
  History,
  Search,
  X,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getErrorMessage, listReviews, pdfUrl } from '../services/api';
import { formatDate } from '../utils/format';

const EMPTY_FILTERS = {
  repository: '',
  pr: '',
  status: '',
  result: '',
  partial: '',
  date_from: '',
  date_to: '',
};
const JOB_STATUSES = ['queued', 'running', 'done', 'error'];
const RESULTS = ['satisfactory', 'attention_required', 'incomplete', 'in_progress', 'error'];
const PAGE_SIZES = [5, 10, 20, 50];

function hasPdf(item) {
  if (Array.isArray(item.reports_available) && item.reports_available.length > 0) return true;
  return Boolean(item.pdf_url);
}

function activeFilterEntries(filters) {
  return Object.entries(filters).filter(([, value]) => String(value ?? '').trim() !== '');
}

export default function HistoryPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const [searchInput, setSearchInput] = useState('');
  const [appliedQuery, setAppliedQuery] = useState('');
  const [draftFilters, setDraftFilters] = useState({ ...EMPTY_FILTERS });
  const [appliedFilters, setAppliedFilters] = useState({ ...EMPTY_FILTERS });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  usePageTitle(t('history.title'));

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError('');
      try {
        const activeFilters = Object.fromEntries(activeFilterEntries(appliedFilters));
        const hasOptions =
          Object.keys(activeFilters).length > 0 || page > 1 || pageSize !== 10;
        const payload = hasOptions
          ? await listReviews(language, appliedQuery, {
              ...activeFilters,
              page,
              page_size: pageSize,
            })
          : await listReviews(language, appliedQuery);
        if (active) setData(payload);
      } catch (err) {
        if (active) {
          setError(getErrorMessage(err, t));
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [language, appliedQuery, appliedFilters, page, pageSize, t, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const handleSearch = (event) => {
    event.preventDefault();
    setAppliedQuery(searchInput.trim());
    setAppliedFilters({ ...draftFilters });
    setPage(1);
  };

  const handleClear = () => {
    setSearchInput('');
    setAppliedQuery('');
    setDraftFilters({ ...EMPTY_FILTERS });
    setAppliedFilters({ ...EMPTY_FILTERS });
    setPage(1);
  };

  const handleFilterChange = (key, value) => {
    setDraftFilters((current) => ({ ...current, [key]: value }));
  };

  const items = Array.isArray(data?.items) ? data.items : [];
  const total = typeof data?.total === 'number' ? data.total : items.length;
  const currentPage = typeof data?.page === 'number' ? data.page : page;
  const totalPages =
    typeof data?.total_pages === 'number'
      ? data.total_pages
      : total > 0
        ? Math.ceil(total / pageSize)
        : 0;
  const activeFilters = useMemo(() => activeFilterEntries(appliedFilters), [appliedFilters]);
  const hasActiveFilters = Boolean(appliedQuery) || activeFilters.length > 0;
  const hasDraft = hasActiveFilters || Boolean(searchInput.trim()) || activeFilterEntries(draftFilters).length > 0;

  return (
    <div className="space-y-5">
      <PageHeader title={t('history.title')} subtitle={t('history.subtitle')} />

      <form onSubmit={handleSearch} className="card p-4 sm:p-5" role="search">
        <label htmlFor="history-search" className="field-label">
          {t('history.searchLabel')}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="history-search"
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder={t('history.searchPlaceholder')}
              className="field-input ps-9"
            />
          </div>
          <div className="flex items-center gap-2">
            <button type="submit" className="btn-primary flex-1 sm:flex-none">
              <Search className="h-4 w-4" aria-hidden="true" />
              {t('history.searchButton')}
            </button>
            {hasDraft ? (
              <button
                type="button"
                onClick={handleClear}
                className="btn-secondary flex-1 sm:flex-none"
                aria-label={t('history.clear')}
              >
                <X className="h-4 w-4" aria-hidden="true" />
                {t('history.clear')}
              </button>
            ) : null}
          </div>
        </div>

        <div className="mt-4 border-t border-slate-100 pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
              {t('history.filtersTitle')}
            </h2>
            {activeFilters.length > 0 ? (
              <span className="chip bg-primary-50 text-primary-700 ring-1 ring-inset ring-primary-200">
                {t('history.filtersActive')} : {activeFilters.length}
              </span>
            ) : null}
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label htmlFor="history-repository" className="field-label">
                {t('history.repositoryLabel')}
              </label>
              <input
                id="history-repository"
                type="text"
                value={draftFilters.repository}
                onChange={(event) => handleFilterChange('repository', event.target.value)}
                placeholder={t('history.repositoryPlaceholder')}
                className="field-input !py-2 !text-xs"
              />
            </div>
            <div>
              <label htmlFor="history-pr" className="field-label">
                {t('history.prLabel')}
              </label>
              <input
                id="history-pr"
                type="text"
                dir="ltr"
                value={draftFilters.pr}
                onChange={(event) => handleFilterChange('pr', event.target.value)}
                placeholder={t('history.prPlaceholder')}
                className="field-input !py-2 !text-xs"
              />
            </div>
            <div>
              <label htmlFor="history-status" className="field-label">
                {t('history.statusLabel')}
              </label>
              <select
                id="history-status"
                value={draftFilters.status}
                onChange={(event) => handleFilterChange('status', event.target.value)}
                className="field-input !py-2 !text-xs"
              >
                <option value="">{t('history.allStatuses')}</option>
                {JOB_STATUSES.map((value) => (
                  <option key={value} value={value}>
                    {t(`stageStatus.${value}`, { defaultValue: value })}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="history-result" className="field-label">
                {t('history.resultLabel')}
              </label>
              <select
                id="history-result"
                value={draftFilters.result}
                onChange={(event) => handleFilterChange('result', event.target.value)}
                className="field-input !py-2 !text-xs"
              >
                <option value="">{t('history.allResults')}</option>
                {RESULTS.map((value) => (
                  <option key={value} value={value}>
                    {t(`status.${value}`, { defaultValue: value })}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="history-partial" className="field-label">
                {t('history.partialLabel')}
              </label>
              <select
                id="history-partial"
                value={draftFilters.partial}
                onChange={(event) => handleFilterChange('partial', event.target.value)}
                className="field-input !py-2 !text-xs"
              >
                <option value="">{t('history.allPartials')}</option>
                <option value="1">{t('history.partialYes')}</option>
                <option value="0">{t('history.partialNo')}</option>
              </select>
            </div>
            <div>
              <label htmlFor="history-date-from" className="field-label">
                {t('history.dateFrom')}
              </label>
              <input
                id="history-date-from"
                type="date"
                value={draftFilters.date_from}
                onChange={(event) => handleFilterChange('date_from', event.target.value)}
                className="field-input !py-2 !text-xs"
              />
            </div>
            <div>
              <label htmlFor="history-date-to" className="field-label">
                {t('history.dateTo')}
              </label>
              <input
                id="history-date-to"
                type="date"
                value={draftFilters.date_to}
                onChange={(event) => handleFilterChange('date_to', event.target.value)}
                className="field-input !py-2 !text-xs"
              />
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="submit" className="btn-secondary !px-3.5 !py-2 text-xs">
              {t('history.applyFilters')}
            </button>
            {hasDraft ? (
              <button
                type="button"
                onClick={handleClear}
                className="btn-ghost !px-3 !py-2 text-xs"
              >
                {t('history.resetFilters')}
              </button>
            ) : null}
          </div>
        </div>

        {data ? (
          <p className="mt-3 text-xs text-slate-500">
            {t('history.itemCount', { count: total })}
            {totalPages > 0 ? (
              <span className="ms-2">
                · {t('history.pageInfo', { page: currentPage, total: totalPages })}
              </span>
            ) : null}
          </p>
        ) : null}
      </form>

      <p className="flex items-start gap-2 rounded-2xl border border-slate-200 bg-white/70 px-4 py-3 text-xs leading-relaxed text-slate-500">
        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {t('history.partialNote')}
      </p>

      {error ? <ErrorBanner message={error} onRetry={reload} /> : null}

      {loading && !data ? <LoadingState /> : null}
      {loading && data ? (
        <p className="text-xs font-medium text-slate-400">{t('common.loading')}</p>
      ) : null}

      {!loading && !error && data && items.length === 0 ? (
        hasActiveFilters ? (
          <EmptyState
            icon={Search}
            title={t('history.noResultsTitle')}
            text={t('history.noResultsText')}
            action={
              <button type="button" className="btn-secondary" onClick={handleClear}>
                {t('history.clear')}
              </button>
            }
          />
        ) : (
          <EmptyState
            icon={History}
            title={t('history.emptyTitle')}
            text={t('history.emptyText')}
            action={
              <Link to="/new-review" className="btn-primary">
                {t('dashboard.startAnalysis')}
              </Link>
            }
          />
        )
      ) : null}

      {items.length > 0 ? (
        <>
          <div className="hidden overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-card md:block">
            <table className="w-full text-start text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3 text-start font-bold">
                    {t('history.project')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-start font-bold">
                    {t('history.pr')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-start font-bold">
                    {t('history.date')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-start font-bold">
                    {t('history.result')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-end font-bold">
                    {t('history.critical')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-end font-bold">
                    {t('history.important')}
                  </th>
                  <th scope="col" className="px-4 py-3 text-end font-bold">
                    {t('history.actions')}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => {
                  const degraded = Array.isArray(item.degraded_agents_labels)
                    ? item.degraded_agents_labels
                    : [];
                  return (
                    <tr key={item.id} className="align-top transition hover:bg-slate-50/70">
                      <td className="px-4 py-3.5">
                        <p className="font-bold text-slate-900">
                          {item.project_name || t('common.projectFallback')}
                        </p>
                        <p className="mt-0.5 text-[11px] text-slate-500">
                          {t('history.reviewId')} :{' '}
                          <span className="tech text-slate-700" dir="ltr">
                            {item.id}
                          </span>
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          {item.partial ? (
                            <span className="inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200">
                              {t('status.partial')}
                            </span>
                          ) : null}
                          {degraded.length > 0 ? (
                            <span
                              className="inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200"
                              title={t('history.degradedAgents')}
                            >
                              {t('history.degradedAgents')} : {degraded.join(', ')}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        {item.pr_url ? (
                          <a
                            href={item.pr_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="link inline-flex items-center gap-1 text-xs"
                            title={t('history.openPr')}
                          >
                            <span className="tech" dir="ltr">
                              #{item.pr_number || 'PR'}
                            </span>
                            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                          </a>
                        ) : (
                          <span className="text-xs text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-xs text-slate-600">
                        {formatDate(item.date, language)}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={item.status} label={item.status_label} />
                      </td>
                      <td className="px-4 py-3.5 text-end text-sm font-bold tabular-nums text-rose-700">
                        {item.critical ?? 0}
                      </td>
                      <td className="px-4 py-3.5 text-end text-sm font-bold tabular-nums text-amber-700">
                        {item.important ?? 0}
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex flex-wrap items-center justify-end gap-2">
                          <Link
                            to={`/reports?review=${encodeURIComponent(item.id)}`}
                            className="btn-primary !px-3 !py-1.5 text-xs"
                          >
                            {t('history.consult')}
                          </Link>
                          {hasPdf(item) ? (
                            <a
                              href={pdfUrl(item.id, 'full', language)}
                              className="btn-secondary !px-2.5 !py-1.5 text-xs"
                              aria-label={`${t('history.downloadPdf')} — ${item.project_name || item.id}`}
                            >
                              <Download className="h-3.5 w-3.5" aria-hidden="true" />
                              {t('history.downloadPdf')}
                            </a>
                          ) : (
                            <span className="text-[11px] text-slate-400">{t('history.noPdf')}</span>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <ul className="space-y-3 md:hidden">
            {items.map((item) => {
              const degraded = Array.isArray(item.degraded_agents_labels)
                ? item.degraded_agents_labels
                : [];
              return (
                <li key={item.id} className="card p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="break-words text-base font-bold text-slate-900">
                        {item.project_name || t('common.projectFallback')}
                      </p>
                      <p className="mt-0.5 break-all text-[11px] text-slate-500">
                        {t('history.reviewId')} :{' '}
                        <span className="tech text-slate-700" dir="ltr">
                          {item.id}
                        </span>
                      </p>
                      <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                        <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" />
                        {formatDate(item.date, language)}
                      </p>
                    </div>
                    <StatusBadge status={item.status} label={item.status_label} />
                  </div>
                  {item.pr_url ? (
                    <a
                      href={item.pr_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="link mt-2 inline-flex items-center gap-1 text-xs"
                    >
                      <span className="tech" dir="ltr">
                        PR #{item.pr_number || ''}
                      </span>
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  ) : null}
                  <div className="mt-3 flex flex-wrap items-center gap-4 text-xs">
                    <span className="font-semibold text-rose-700">
                      {t('history.critical')} : {item.critical ?? 0}
                    </span>
                    <span className="font-semibold text-amber-700">
                      {t('history.important')} : {item.important ?? 0}
                    </span>
                    {item.partial ? (
                      <span className="text-amber-800">{t('status.partial')}</span>
                    ) : null}
                    {degraded.length > 0 ? (
                      <span className="text-amber-800">
                        {t('history.degradedAgents')} : {degraded.join(', ')}
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                    <Link
                      to={`/reports?review=${encodeURIComponent(item.id)}`}
                      className="btn-primary flex-1 !px-3 !py-2 text-xs"
                    >
                      {t('history.consult')}
                    </Link>
                    {hasPdf(item) ? (
                      <a
                        href={pdfUrl(item.id, 'full', language)}
                        className="btn-secondary !px-3 !py-2 text-xs"
                        aria-label={`${t('history.downloadPdf')} — ${item.project_name || item.id}`}
                      >
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        {t('history.downloadPdf')}
                      </a>
                    ) : (
                      <span className="text-[11px] text-slate-400">{t('history.noPdf')}</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white/80 px-4 py-3.5 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-2">
              <label htmlFor="history-page-size" className="font-semibold text-slate-500">
                {t('history.pageSizeLabel')}
              </label>
              <select
                id="history-page-size"
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value));
                  setPage(1);
                }}
                className="field-input !w-auto !py-1.5 !text-xs"
              >
                {PAGE_SIZES.map((size) => (
                  <option key={size} value={size}>
                    {size}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span>{t('history.pageInfo', { page: currentPage, total: totalPages })}</span>
              <button
                type="button"
                onClick={() => setPage((value) => Math.max(1, value - 1))}
                disabled={currentPage <= 1 || loading}
                className="btn-secondary !px-3 !py-1.5 text-xs disabled:cursor-not-allowed disabled:opacity-50"
              >
                <ChevronLeft className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
                {t('history.previousPage')}
              </button>
              <button
                type="button"
                onClick={() => setPage((value) => Math.min(totalPages || 1, value + 1))}
                disabled={currentPage >= totalPages || loading}
                className="btn-secondary !px-3 !py-1.5 text-xs disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t('history.nextPage')}
                <ChevronRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
              </button>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
