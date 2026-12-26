import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  FileText,
  Info,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import IssueCard from '../components/issues/IssueCard';
import IssueFilters from '../components/issues/IssueFilters';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getDashboard, getErrorMessage, getReview } from '../services/api';

const DOMAINS = ['security', 'quality', 'dependencies', 'synthesis'];
const SEVERITY_GROUP_ORDER = ['critical', 'important', 'remark', 'unknown'];
const GROUP_LABEL_KEYS = {
  critical: 'issues.groupCritical',
  important: 'issues.groupImportant',
  remark: 'issues.groupRemarks',
  unknown: 'issues.groupUnclassified',
};
const GROUP_STYLES = {
  critical: 'border-s-rose-500 bg-rose-50/70 text-rose-900',
  important: 'border-s-amber-500 bg-amber-50/70 text-amber-900',
  remark: 'border-s-sky-500 bg-sky-50/70 text-sky-900',
  unknown: 'border-s-slate-400 bg-slate-100 text-slate-800',
};
const ACTIVE_STATUSES = ['new', 'modified'];

function resolveIssueStatus(issue) {
  if (['new', 'modified', 'fixed', 'existing', 'unknown'].includes(issue.status)) {
    return issue.status;
  }
  if (issue.scope === 'active') return 'new';
  if (['fixed', 'existing', 'unknown'].includes(issue.scope)) return issue.scope;
  return 'unknown';
}

function matchesSearch(issue, query) {
  if (!query) return true;
  const haystack = [
    issue.id,
    issue.title,
    issue.file,
    ...(Array.isArray(issue.files) ? issue.files : []),
    issue.category_label,
    issue.agent_label,
    issue.tool,
    issue.explanation,
    issue.consequence,
    ...(Array.isArray(issue.finding_ids) ? issue.finding_ids : []),
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return haystack.includes(query);
}

function IssueGroup({ severity, issues }) {
  const { t } = useTranslation();
  if (issues.length === 0) return null;
  return (
    <section className="space-y-3" data-group={severity}>
      <div
        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border-s-4 px-3.5 py-2.5 ${
          GROUP_STYLES[severity] || GROUP_STYLES.unknown
        }`}
      >
        <h3 className="text-sm font-extrabold uppercase tracking-wide">
          {t(GROUP_LABEL_KEYS[severity] || 'issues.groupUnclassified')}
        </h3>
        <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs font-bold tabular-nums ring-1 ring-inset ring-black/5">
          {issues.length}
        </span>
      </div>
      {severity === 'unknown' ? (
        <p className="flex items-start gap-1.5 rounded-xl bg-slate-50 px-3 py-2 text-xs leading-relaxed text-slate-600">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {t('issues.unknownSeverityNote')}
        </p>
      ) : null}
      <div className="space-y-3">
        {issues.map((issue) => (
          <IssueCard
            key={`${issue.report_type}-${issue.id}-${issue.file}-${issue.line}`}
            issue={issue}
          />
        ))}
      </div>
    </section>
  );
}

export default function IssuesPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const [searchParams] = useSearchParams();
  const queryReviewId = (searchParams.get('review') || '').trim();
  const categoryParam = (searchParams.get('category') || '').trim();

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  const [tab, setTab] = useState('active');
  const [severity, setSeverity] = useState('all');
  const [domain, setDomain] = useState(DOMAINS.includes(categoryParam) ? categoryParam : 'all');
  const [search, setSearch] = useState('');
  const [agent, setAgent] = useState('all');
  const [status, setStatus] = useState('all');
  const [file, setFile] = useState('');

  usePageTitle(t('issues.title'));

  useEffect(() => {
    if (DOMAINS.includes(categoryParam)) {
      setDomain(categoryParam);
    } else if (!categoryParam) {
      setDomain('all');
    }
  }, [categoryParam]);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError('');
      try {
        let reviewId = queryReviewId;
        if (!reviewId) {
          const dashboard = await getDashboard(language);
          reviewId = dashboard?.review_id || '';
        }
        if (!reviewId) {
          if (active) setData(null);
          return;
        }
        const detail = await getReview(reviewId, language);
        if (active) setData(detail);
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
  }, [queryReviewId, language, t, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const issues = useMemo(() => (Array.isArray(data?.issues) ? data.issues : []), [data]);
  const activeIssues = useMemo(
    () => issues.filter((issue) => issue.scope === 'active'),
    [issues],
  );
  const otherIssues = useMemo(
    () => issues.filter((issue) => issue.scope !== 'active'),
    [issues],
  );

  const agentOptions = useMemo(() => {
    const seen = new Map();
    for (const issue of issues) {
      const key = issue.agent?.key || 'unknown';
      if (!seen.has(key)) {
        seen.set(key, issue.agent_label || t(`agent.${key}`, { defaultValue: t('agent.unknown') }));
      }
    }
    return Array.from(seen.entries()).map(([key, label]) => ({ key, label }));
  }, [issues, t]);

  const baseIssues = tab === 'active' ? activeIssues : otherIssues;
  const filteredIssues = useMemo(() => {
    const query = search.trim().toLowerCase();
    const fileQuery = file.trim().toLowerCase();
    return baseIssues.filter((issue) => {
      if (severity !== 'all' && issue.severity !== severity) return false;
      if (domain !== 'all' && issue.domain !== domain) return false;
      if (agent !== 'all' && (issue.agent?.key || 'unknown') !== agent) return false;
      if (status !== 'all' && resolveIssueStatus(issue) !== status) return false;
      if (fileQuery) {
        const files = [issue.file, ...(Array.isArray(issue.files) ? issue.files : [])]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (!files.includes(fileQuery)) return false;
      }
      if (!matchesSearch(issue, query)) return false;
      return true;
    });
  }, [baseIssues, severity, domain, agent, status, file, search]);

  const grouped = useMemo(() => {
    const groups = {};
    for (const key of SEVERITY_GROUP_ORDER) {
      groups[key] = filteredIssues.filter((issue) => {
        if (key === 'unknown') return !['critical', 'important', 'remark'].includes(issue.severity);
        return issue.severity === key;
      });
    }
    return groups;
  }, [filteredIssues]);

  const synthesisReport = useMemo(
    () => (data?.reports || []).find((report) => report.key === 'synthesis'),
    [data],
  );
  const strengths = Array.isArray(synthesisReport?.strengths) ? synthesisReport.strengths : [];

  const inProgress =
    data && (data.job_status === 'queued' || data.job_status === 'running' || data.status === 'in_progress');
  const partial = Boolean(data?.partial);
  const canClaimGood =
    Boolean(data) &&
    !inProgress &&
    !partial &&
    data.job_status === 'done' &&
    activeIssues.length === 0;

  const hasActiveFilters =
    severity !== 'all' ||
    domain !== 'all' ||
    search.trim() !== '' ||
    agent !== 'all' ||
    status !== 'all' ||
    file.trim() !== '';

  const resetFilters = useCallback(() => {
    setTab('active');
    setSeverity('all');
    setDomain('all');
    setSearch('');
    setAgent('all');
    setStatus('all');
    setFile('');
  }, []);

  const handleStatusChange = (nextStatus) => {
    setStatus(nextStatus);
    if (ACTIVE_STATUSES.includes(nextStatus)) {
      setTab('active');
    } else if (['fixed', 'existing', 'unknown'].includes(nextStatus)) {
      setTab('other');
    }
  };

  const handleTabChange = (nextTab) => {
    setTab(nextTab);
    setSeverity('all');
    if (status !== 'all') {
      if (nextTab === 'active' && !ACTIVE_STATUSES.includes(status)) setStatus('all');
      if (nextTab === 'other' && ACTIVE_STATUSES.includes(status)) setStatus('all');
    }
  };

  if (loading && !data) {
    return (
      <>
        <PageHeader title={t('issues.title')} subtitle={t('issues.subtitle')} />
        <LoadingState />
      </>
    );
  }

  if (error && !data) {
    return (
      <>
        <PageHeader title={t('issues.title')} subtitle={t('issues.subtitle')} />
        <ErrorBanner message={error} onRetry={reload} />
        <div className="mt-4">
          <EmptyState
            icon={ClipboardList}
            title={t('issues.emptyTitle')}
            text={t('issues.emptyHint')}
            action={
              <Link to="/new-review" className="btn-primary">
                {t('dashboard.startAnalysis')}
              </Link>
            }
          />
        </div>
      </>
    );
  }

  if (!data) {
    return (
      <>
        <PageHeader title={t('issues.title')} subtitle={t('issues.subtitle')} />
        <EmptyState
          icon={ClipboardList}
          title={t('issues.emptyTitle')}
          text={t('issues.emptyHint')}
          action={
            <Link to="/new-review" className="btn-primary">
              {t('dashboard.startAnalysis')}
            </Link>
          }
        />
      </>
    );
  }

  const reviewId = data.id;

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('issues.title')}
        subtitle={t('issues.subtitle')}
        actions={
          <>
            <Link to={`/reports?review=${encodeURIComponent(reviewId)}`} className="btn-secondary">
              <FileText className="h-4 w-4" aria-hidden="true" />
              {t('issues.backToReports')}
            </Link>
          </>
        }
      />

      <section className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
        <div className="min-w-0">
          <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
            {t('issues.chooseReview')}
          </p>
          <h2 className="mt-0.5 break-words text-base font-bold text-slate-900">
            {data.project_name || t('common.projectFallback')}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {t('issues.reviewId')} :{' '}
            <span className="tech font-semibold text-slate-700" dir="ltr">
              {reviewId}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={data.status} label={data.status_label} />
          {data.job_status_label ? (
            <span className="chip bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">
              {data.job_status_label}
            </span>
          ) : null}
          {partial ? (
            <span className="chip bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200">
              {t('status.partial')}
            </span>
          ) : null}
        </div>
      </section>

      {error ? <ErrorBanner message={error} onRetry={reload} /> : null}

      {inProgress ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-primary-200 bg-primary-50/60 px-4 py-3.5 text-sm text-primary-900 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary-600" aria-hidden="true" />
            <p className="leading-relaxed">{t('newReview.resultRunning')}</p>
          </div>
          <Link
            to={`/new-review?review=${encodeURIComponent(reviewId)}`}
            className="btn-primary shrink-0 !px-3.5 !py-2 text-xs"
          >
            {t('dashboard.followProgress')}
            <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
          </Link>
        </div>
      ) : null}

      {partial && !inProgress ? (
        <p className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-relaxed text-amber-900">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          {t('dashboard.partialNote')}
        </p>
      ) : null}

      <IssueFilters
        severity={severity}
        onSeverityChange={setSeverity}
        domain={domain}
        onDomainChange={setDomain}
        tab={tab}
        onTabChange={handleTabChange}
        activeCount={activeIssues.length}
        otherCount={otherIssues.length}
        search={search}
        onSearchChange={setSearch}
        agent={agent}
        onAgentChange={setAgent}
        status={status}
        onStatusChange={handleStatusChange}
        file={file}
        onFileChange={setFile}
        agents={agentOptions}
        hasActiveFilters={hasActiveFilters}
        onReset={resetFilters}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <p>{t('issues.showingCount', { shown: filteredIssues.length, total: baseIssues.length })}</p>
        <p>{t('issues.paginationHint')}</p>
      </div>

      {tab === 'active' ? (
        filteredIssues.length > 0 ? (
          <div className="space-y-6">
            {SEVERITY_GROUP_ORDER.map((key) => (
              <IssueGroup key={key} severity={key} issues={grouped[key]} />
            ))}
          </div>
        ) : activeIssues.length === 0 ? (
          canClaimGood ? (
            <section
              className="card border-s-4 border-s-emerald-500 p-5 sm:p-6"
              data-group="good"
            >
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
                  <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-emerald-900">{t('issues.groupGood')}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-emerald-800">
                    {t('issues.goodHint')}
                  </p>
                </div>
              </div>
              {strengths.length > 0 ? (
                <div className="mt-4 rounded-2xl border border-emerald-100 bg-emerald-50/50 p-4">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-emerald-800">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    {t('issues.strengthsTitle')}
                  </h4>
                  <p className="mt-1 text-xs text-emerald-800/80">{t('issues.strengthsHint')}</p>
                  <ul className="mt-2 list-disc space-y-1 ps-5 text-sm leading-relaxed text-emerald-950">
                    {strengths.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </section>
          ) : (
            <div className="card flex flex-col items-center px-6 py-10 text-center">
              <ShieldCheck className="h-8 w-8 text-slate-300" aria-hidden="true" />
              <p className="mt-3 text-sm font-semibold text-slate-700">{t('common.noData')}</p>
              <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-500">
                {t('issues.noIssuesHint')}
              </p>
            </div>
          )
        ) : (
          <EmptyState
            icon={ClipboardList}
            title={t('issues.noIssuesFound')}
            text={t('issues.noIssuesHint')}
            action={
              <button type="button" className="btn-secondary" onClick={resetFilters}>
                {t('issues.resetAllFilters')}
              </button>
            }
          />
        )
      ) : filteredIssues.length > 0 ? (
        <section className="space-y-3" data-group="other">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border-s-4 border-s-slate-400 bg-slate-100 px-3.5 py-2.5 text-slate-800">
            <h3 className="text-sm font-extrabold uppercase tracking-wide">
              {t('issues.otherTitle')}
            </h3>
            <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs font-bold tabular-nums ring-1 ring-inset ring-black/5">
              {filteredIssues.length}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-slate-500">{t('issues.otherHint')}</p>
          <div className="space-y-3">
            {filteredIssues.map((issue) => (
              <IssueCard
                key={`${issue.report_type}-${issue.id}-${issue.file}-${issue.line}`}
                issue={issue}
              />
            ))}
          </div>
        </section>
      ) : (
        <EmptyState
          icon={ClipboardList}
          title={t('issues.noIssuesFound')}
          text={t('issues.noIssuesHint')}
          action={
            <button type="button" className="btn-secondary" onClick={resetFilters}>
              {t('issues.resetAllFilters')}
            </button>
          }
        />
      )}
    </div>
  );
}
