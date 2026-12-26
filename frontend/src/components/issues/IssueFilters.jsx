import { Filter, Layers, Search, UserRound, Wrench } from 'lucide-react';
import { useTranslation } from 'react-i18next';

const SEVERITIES = [
  { key: 'all', labelKey: 'issues.all' },
  { key: 'critical', labelKey: 'severity.critical' },
  { key: 'important', labelKey: 'severity.important' },
  { key: 'remark', labelKey: 'severity.remark' },
  { key: 'unknown', labelKey: 'severity.unknown' },
];

const DOMAINS = ['security', 'quality', 'dependencies', 'synthesis'];
const STATUSES = [
  { key: 'new', labelKey: 'issues.statusNew' },
  { key: 'modified', labelKey: 'issues.statusModified' },
  { key: 'fixed', labelKey: 'issues.statusFixed' },
  { key: 'existing', labelKey: 'issues.statusExisting' },
  { key: 'unknown', labelKey: 'issues.statusUnknown' },
];

export default function IssueFilters({
  severity,
  onSeverityChange,
  domain,
  onDomainChange,
  tab,
  onTabChange,
  activeCount = 0,
  otherCount = 0,
  search = '',
  onSearchChange,
  agent = 'all',
  onAgentChange,
  status = 'all',
  onStatusChange,
  file = '',
  onFileChange,
  agents = [],
  hasActiveFilters = false,
  onReset,
}) {
  const { t } = useTranslation();

  return (
    <div className="card p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 pb-4">
        <div className="inline-flex rounded-xl bg-slate-100 p-1" role="tablist" aria-label={t('issues.title')}>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'active'}
            onClick={() => onTabChange('active')}
            className={`rounded-lg px-3.5 py-2 text-xs font-bold transition ${
              tab === 'active'
                ? 'bg-white text-primary-800 shadow-soft'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {t('issues.activeTab')}
            <span className="ms-1.5 rounded-full bg-primary-100 px-1.5 py-0.5 text-[10px] tabular-nums text-primary-800">
              {activeCount}
            </span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'other'}
            onClick={() => onTabChange('other')}
            className={`rounded-lg px-3.5 py-2 text-xs font-bold transition ${
              tab === 'other'
                ? 'bg-white text-primary-800 shadow-soft'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {t('issues.otherTab')}
            <span className="ms-1.5 rounded-full bg-slate-200 px-1.5 py-0.5 text-[10px] tabular-nums text-slate-700">
              {otherCount}
            </span>
          </button>
        </div>
        {hasActiveFilters && onReset ? (
          <button type="button" onClick={onReset} className="btn-ghost ms-auto !px-2.5 !py-1.5 text-xs">
            {t('issues.resetAllFilters')}
          </button>
        ) : null}
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label htmlFor="issues-search" className="field-label">
            {t('issues.searchLabel')}
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute start-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="issues-search"
              type="search"
              value={search}
              onChange={(event) => onSearchChange?.(event.target.value)}
              placeholder={t('issues.searchPlaceholder')}
              className="field-input !py-2 ps-8 !text-xs"
            />
          </div>
        </div>

        <label className="block text-xs font-semibold text-slate-500">
          <span className="field-label flex items-center gap-1.5">
            <UserRound className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.filterAgent')}
          </span>
          <select
            value={agent}
            onChange={(event) => onAgentChange?.(event.target.value)}
            aria-label={t('issues.filterAgent')}
            className="field-input mt-1 !py-2 !text-xs"
          >
            <option value="all">{t('issues.allAgents')}</option>
            {agents.map((item) => (
              <option key={item.key} value={item.key}>
                {item.label}
              </option>
            ))}
          </select>
        </label>

        <label className="block text-xs font-semibold text-slate-500">
          <span className="field-label flex items-center gap-1.5">
            <Filter className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.filterStatus')}
          </span>
          <select
            value={status}
            onChange={(event) => onStatusChange?.(event.target.value)}
            aria-label={t('issues.filterStatus')}
            className="field-input mt-1 !py-2 !text-xs"
          >
            <option value="all">{t('issues.allStatuses')}</option>
            {STATUSES.map((item) => (
              <option key={item.key} value={item.key}>
                {t(item.labelKey)}
              </option>
            ))}
          </select>
        </label>

        <div>
          <label htmlFor="issues-file-filter" className="field-label flex items-center gap-1.5">
            <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.filterFile')}
          </label>
          <input
            id="issues-file-filter"
            type="text"
            dir="ltr"
            value={file}
            onChange={(event) => onFileChange?.(event.target.value)}
            placeholder={t('issues.filePlaceholder')}
            className="field-input !py-2 !text-xs"
          />
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-500">
            <Filter className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.filterSeverity')}
          </span>
          {SEVERITIES.map((item) => {
            const active = severity === item.key;
            return (
              <button
                key={item.key}
                type="button"
                aria-pressed={active}
                onClick={() => onSeverityChange(item.key)}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? 'bg-primary-600 text-white shadow-sm'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200 hover:text-slate-900'
                }`}
              >
                {t(item.labelKey)}
              </button>
            );
          })}
        </div>

        <label className="flex items-center gap-2 text-xs font-semibold text-slate-500">
          <Layers className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="sr-only sm:not-sr-only">{t('issues.filterCategory')}</span>
          <select
            value={domain}
            onChange={(event) => onDomainChange(event.target.value)}
            aria-label={t('issues.filterCategory')}
            className="field-input !w-auto !py-1.5 !text-xs"
          >
            <option value="all">{t('issues.allCategories')}</option>
            {DOMAINS.map((key) => (
              <option key={key} value={key}>
                {t(`domain.${key}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
    </div>
  );
}
