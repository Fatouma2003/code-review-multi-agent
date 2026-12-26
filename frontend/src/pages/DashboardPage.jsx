import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CalendarDays,
  ExternalLink,
  FileText,
  FlaskConical,
  FolderGit2,
  PlusCircle,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import CategoryCard from '../components/dashboard/CategoryCard';
import CountsStrip from '../components/dashboard/CountsStrip';
import CoverageBlock from '../components/reports/CoverageBlock';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getDashboard, getErrorMessage } from '../services/api';
import { formatDate } from '../utils/format';

export default function DashboardPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  usePageTitle(t('nav.dashboard'));

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const payload = await getDashboard(language);
      setData(payload);
    } catch (err) {
      setError(getErrorMessage(err, t));
    } finally {
      setLoading(false);
    }
  }, [language, t]);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError('');
      try {
        const payload = await getDashboard(language);
        if (active) setData(payload);
      } catch (err) {
        if (active) setError(getErrorMessage(err, t));
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [language, t]);

  if (loading && !data) {
    return (
      <>
        <PageHeader title={t('dashboard.title')} subtitle={t('dashboard.subtitle')} />
        <LoadingState />
      </>
    );
  }

  if (error && !data) {
    return (
      <>
        <PageHeader title={t('dashboard.title')} subtitle={t('dashboard.subtitle')} />
        <ErrorBanner message={error} onRetry={load} />
      </>
    );
  }

  if (!data || !data.review_id) {
    return (
      <>
        <PageHeader title={t('dashboard.title')} subtitle={t('dashboard.subtitle')} />
        <EmptyState
          icon={ShieldCheck}
          title={t('dashboard.emptyTitle')}
          text={t('dashboard.emptyText')}
          action={
            <Link to="/new-review" className="btn-primary">
              <PlusCircle className="h-4 w-4" aria-hidden="true" />
              {t('dashboard.startAnalysis')}
            </Link>
          }
        />
      </>
    );
  }

  const inProgress = data.status === 'in_progress';
  const statusCounts = data.status_counts || data.summary || {};
  const statusItems = [
    { key: 'new', tone: 'bg-primary-50 text-primary-700 ring-primary-200' },
    { key: 'modified', tone: 'bg-sky-50 text-sky-700 ring-sky-200' },
    { key: 'existing', tone: 'bg-slate-100 text-slate-600 ring-slate-200' },
    { key: 'fixed', tone: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
    { key: 'unknown', tone: 'bg-slate-100 text-slate-600 ring-slate-200' },
  ];
  const distributions = data.distributions || null;
  const distributionGroups = [
    { key: 'by_severity', titleKey: 'dashboard.bySeverity' },
    { key: 'by_domain', titleKey: 'dashboard.byDomain' },
    { key: 'by_agent', titleKey: 'dashboard.byAgent' },
  ];
  const agents = Array.isArray(data.agents) ? data.agents : [];
  const evolution = Array.isArray(data.evolution) ? data.evolution : [];

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('dashboard.title')}
        subtitle={t('dashboard.subtitle')}
        actions={
          <Link to="/new-review" className="btn-secondary">
            <PlusCircle className="h-4 w-4" aria-hidden="true" />
            {t('nav.newReview')}
          </Link>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={load} /> : null}

      <section className="card overflow-hidden" aria-labelledby="latest-review-title">
        <div className="bg-gradient-to-br from-primary-50 via-white to-blue-50/60 px-5 py-5 sm:px-6 sm:py-6">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-primary-700 ring-1 ring-inset ring-primary-200">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('dashboard.latestAnalysis')}
                </span>
                <StatusBadge status={data.status} label={data.status_label} />
                {data.partial ? (
                  <span className="chip bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200">
                    {t('status.partial')}
                  </span>
                ) : null}
              </div>

              <h2
                id="latest-review-title"
                className="mt-3 flex items-center gap-2 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl"
              >
                <FolderGit2 className="h-6 w-6 shrink-0 text-primary-600" aria-hidden="true" />
                <span className="break-words">{data.project_name || t('common.projectFallback')}</span>
              </h2>

              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-sm text-slate-600">
                <span className="flex items-center gap-1.5">
                  {t('dashboard.reviewId')} :{' '}
                  <span className="tech text-xs font-semibold text-slate-700" dir="ltr">
                    {data.review_id}
                  </span>
                </span>
                {data.date ? (
                  <span className="flex items-center gap-1.5">
                    <CalendarDays className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    {t('dashboard.lastAnalysis')} : {formatDate(data.date, language)}
                  </span>
                ) : null}
                {data.pr_url ? (
                  <a
                    href={data.pr_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="link inline-flex items-center gap-1 text-xs"
                  >
                    <span className="tech" dir="ltr">PR</span>
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                ) : null}
              </div>

              {inProgress ? (
                <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-primary-200 bg-white/80 px-3.5 py-3 text-sm text-primary-900">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-primary-600" aria-hidden="true" />
                  <div>
                    <p className="font-semibold">{t('dashboard.activeAnalysis')}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-primary-800">
                      {t('dashboard.activeText')}
                    </p>
                  </div>
                </div>
              ) : null}

              {data.error?.message ? (
                <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
                  <p className="font-semibold">{t('status.error')}</p>
                  <p className="mt-0.5 text-xs leading-relaxed">{data.error.message}</p>
                </div>
              ) : null}

              <div className="mt-5">
                <h3 className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500">
                  {t('dashboard.overallState')}
                </h3>
                <CountsStrip summary={data.summary || {}} />
                <p className="mt-2 text-xs text-slate-500">
                  {data.summary?.total || 0} {t('dashboard.totalActive')} ·{' '}
                  {data.summary?.all || 0} {t('dashboard.allFindings')}
                </p>
                <div className="mt-3">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    {t('dashboard.statusBreakdown')}
                  </h3>
                  <p className="mt-0.5 text-xs text-slate-500">{t('dashboard.statusBreakdownHint')}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {statusItems.map((item) => (
                      <span
                        key={item.key}
                        className={`chip ring-1 ring-inset ${item.tone}`}
                        data-status-count={item.key}
                      >
                        {t(`finding.${item.key}`)} :{' '}
                        <span className="tabular-nums">{statusCounts[item.key] ?? 0}</span>
                      </span>
                    ))}
                    <span className="chip bg-white text-slate-700 ring-1 ring-inset ring-slate-200">
                      {t('dashboard.allFindings')} :{' '}
                      <span className="tabular-nums">{statusCounts.all ?? 0}</span>
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="w-full rounded-2xl border border-primary-100 bg-white/90 p-4 shadow-soft lg:max-w-sm">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                {t('dashboard.recommendation')}
              </h3>
              <p className="mt-2 text-sm font-medium leading-relaxed text-slate-800">
                {data.recommendation}
              </p>
              {data.partial ? (
                <p className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-800">
                  {t('dashboard.partialNote')}
                </p>
              ) : null}

              <div className="mt-4 flex flex-col gap-2">
                {inProgress ? (
                  <Link
                    to={`/new-review?review=${encodeURIComponent(data.review_id)}`}
                    className="btn-primary w-full"
                  >
                    {t('dashboard.followProgress')}
                    <ArrowRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
                  </Link>
                ) : (
                  <>
                    <Link
                      to={`/issues?review=${encodeURIComponent(data.review_id)}`}
                      className="btn-primary w-full"
                    >
                      {t('dashboard.viewIssues')}
                      <ArrowRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
                    </Link>
                    <Link
                      to={`/reports?review=${encodeURIComponent(data.review_id)}`}
                      className="btn-secondary w-full"
                    >
                      <FileText className="h-4 w-4" aria-hidden="true" />
                      {t('dashboard.viewReports')}
                    </Link>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="categories-title">
        <div className="mb-4">
          <h2 id="categories-title" className="text-lg font-extrabold tracking-tight text-slate-900">
            {t('dashboard.categoriesTitle')}
          </h2>
          <p className="mt-1 text-sm text-slate-600">{t('dashboard.categoriesSubtitle')}</p>
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          {(data.categories || []).map((category) => (
            <CategoryCard key={category.key} category={category} reviewId={data.review_id} />
          ))}
        </div>
      </section>

      {distributions ? (
        <section aria-labelledby="distributions-title">
          <div className="mb-4">
            <h2 id="distributions-title" className="text-lg font-extrabold tracking-tight text-slate-900">
              {t('dashboard.distributionsTitle')}
            </h2>
            <p className="mt-1 text-sm text-slate-600">{t('dashboard.distributionsSubtitle')}</p>
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            {distributionGroups.map((group) => {
              const entries = Object.entries(distributions[group.key] || {});
              if (entries.length === 0) return null;
              return (
                <div key={group.key} className="card p-4 sm:p-5" data-distribution={group.key}>
                  <h3 className="text-sm font-bold text-slate-900">{t(group.titleKey)}</h3>
                  <ul className="mt-3 space-y-2">
                    {entries.map(([key, item]) => {
                      const counts = item?.counts || {};
                      return (
                        <li
                          key={key}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50/70 px-3 py-2 text-xs"
                        >
                          <span className="font-semibold text-slate-700">
                            {t(item?.label_key || key, { defaultValue: key })}
                          </span>
                          <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-slate-500">
                            <span className="font-bold text-slate-800 tabular-nums">
                              {counts.total ?? 0} {t('dashboard.activeShort')}
                            </span>
                            <span className="tabular-nums">
                              {counts.all ?? 0} {t('dashboard.totalShort')}
                            </span>
                            <span className="tabular-nums text-emerald-700">
                              {counts.fixed ?? 0} {t('dashboard.fixedShort')}
                            </span>
                            <span className="tabular-nums">
                              {counts.existing ?? 0} {t('dashboard.existingShort')}
                            </span>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      {agents.length > 0 ? (
        <section aria-labelledby="agents-title">
          <div className="mb-4">
            <h2 id="agents-title" className="flex items-center gap-2 text-lg font-extrabold tracking-tight text-slate-900">
              <Users className="h-5 w-5 text-primary-600" aria-hidden="true" />
              {t('dashboard.agentsTitle')}
            </h2>
            <p className="mt-1 text-sm text-slate-600">{t('dashboard.agentsSubtitle')}</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {agents.map((agent) => (
              <article key={agent.report_key || agent.key} className="card-soft p-4" data-agent={agent.key}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900">
                    {t(agent.label_key || `agent.${agent.key}`, { defaultValue: t('agent.unknown') })}
                  </h3>
                  <StatusBadge
                    status={
                      agent.status === 'available'
                        ? 'done'
                        : agent.status === 'partial'
                          ? 'partial'
                          : agent.status === 'missing'
                            ? 'unavailable'
                            : agent.status === 'error'
                              ? 'failed'
                              : agent.status
                    }
                    label={agent.status_label}
                  />
                </div>
                <p className="mt-3 text-xs text-slate-600">
                  <span className="text-lg font-extrabold tabular-nums text-slate-900">
                    {agent.findings_count ?? 0}
                  </span>{' '}
                  {t('dashboard.agentFindings')}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {agent.agent_status_label || ''}
                </p>
                {agent.degraded ? (
                  <span className="mt-2 inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-inset ring-amber-200">
                    {t('dashboard.agentDegraded')}
                  </span>
                ) : null}
                {agent.files_analyzed !== null && agent.files_analyzed !== undefined ? (
                  <p className="mt-2 text-[11px] text-slate-500">
                    {t('coverage.files_analyzed')} : <span className="tabular-nums">{agent.files_analyzed}</span>
                  </p>
                ) : null}
              </article>
            ))}
          </div>
        </section>
      ) : null}

      <section aria-labelledby="evolution-title">
        <div className="mb-4">
          <h2 id="evolution-title" className="flex items-center gap-2 text-lg font-extrabold tracking-tight text-slate-900">
            <Activity className="h-5 w-5 text-primary-600" aria-hidden="true" />
            {t('dashboard.evolutionTitle')}
          </h2>
          <p className="mt-1 text-sm text-slate-600">{t('dashboard.evolutionSubtitle')}</p>
        </div>
        {evolution.length > 0 ? (
          <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {evolution.map((item) => (
              <li key={item.review_id} className="card-soft p-3.5">
                <Link to={`/reports?review=${encodeURIComponent(item.review_id)}`} className="block">
                  <p className="break-words text-sm font-bold text-slate-900">
                    {item.project_name || t('common.projectFallback')}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {formatDate(item.date, language)}
                  </p>
                  <div className="mt-2">
                    <StatusBadge status={item.status} label={item.status_label} />
                  </div>
                  <p className="mt-2 text-xs text-slate-600">
                    {(item.summary?.total ?? 0)} {t('dashboard.activeShort')} ·{' '}
                    {(item.summary?.all ?? 0)} {t('dashboard.totalShort')}
                  </p>
                </Link>
              </li>
            ))}
          </ol>
        ) : (
          <p className="rounded-2xl border border-slate-200 bg-white/70 px-4 py-3 text-xs text-slate-500">
            {t('dashboard.evolutionEmpty')}
          </p>
        )}
      </section>

      {data.coverage ? (
        <section aria-labelledby="dashboard-coverage-title">
          <div className="mb-4">
            <h2 id="dashboard-coverage-title" className="text-lg font-extrabold tracking-tight text-slate-900">
              {t('dashboard.coverageTitle')}
            </h2>
            <p className="mt-1 text-sm text-slate-600">{t('dashboard.coverageSubtitle')}</p>
          </div>
          <CoverageBlock coverage={data.coverage} showHeading={false} />
        </section>
      ) : null}

      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white/70 px-4 py-3.5 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
        <p className="leading-relaxed">{t('dashboard.privacyNote')}</p>
        <Link to="/evaluation" className="link inline-flex shrink-0 items-center gap-1.5">
          <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
          {t('dashboard.evaluationLink')}
        </Link>
      </div>
    </div>
  );
}
