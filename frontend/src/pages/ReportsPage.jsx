import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CalendarDays,
  Download,
  ExternalLink,
  FileText,
  FolderGit2,
  Info,
  Package,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import CountsStrip from '../components/dashboard/CountsStrip';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import ReportSection from '../components/reports/ReportSection';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import {
  getDashboard,
  getErrorMessage,
  getReview,
  pdfUrl,
  zipDownloadUrl,
} from '../services/api';
import { formatDate } from '../utils/format';

export default function ReportsPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const queryReviewId = (searchParams.get('review') || '').trim();

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  usePageTitle(t('reports.title'));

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

  useEffect(() => {
    if (!data || !location.hash) return;
    const target = document.getElementById(location.hash.slice(1));
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [data, location.hash]);

  const reports = useMemo(() => (Array.isArray(data?.reports) ? data.reports : []), [data]);
  const hasAnyReport = reports.some((section) => section.status === 'available');
  const inProgress =
    data && (data.job_status === 'queued' || data.job_status === 'running' || data.status === 'in_progress');

  if (loading && !data) {
    return (
      <>
        <PageHeader title={t('reports.title')} subtitle={t('reports.subtitle')} />
        <LoadingState />
      </>
    );
  }

  if (error && !data) {
    return (
      <>
        <PageHeader title={t('reports.title')} subtitle={t('reports.subtitle')} />
        <ErrorBanner message={error} onRetry={reload} />
      </>
    );
  }

  if (!data) {
    return (
      <>
        <PageHeader title={t('reports.title')} subtitle={t('reports.subtitle')} />
        <EmptyState
          icon={FileText}
          title={t('reports.emptyTitle')}
          text={t('reports.emptyHint')}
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
    <div className="space-y-6">
      <PageHeader
        title={t('reports.title')}
        subtitle={t('reports.subtitle')}
        actions={
          <>
            {hasAnyReport ? (
              <a href={pdfUrl(reviewId, 'full', language)} className="btn-primary">
                <Download className="h-4 w-4" aria-hidden="true" />
                {t('reports.downloadFullPdf')}
              </a>
            ) : null}
            {hasAnyReport ? (
              <a
                href={pdfUrl(reviewId, 'full', language, true)}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-secondary"
              >
                <ExternalLink className="h-4 w-4" aria-hidden="true" />
                {t('reports.openPdf')}
              </a>
            ) : null}
            {hasAnyReport ? (
              <a href={zipDownloadUrl(reviewId)} download className="btn-secondary">
                <Package className="h-4 w-4" aria-hidden="true" />
                {t('reports.downloadZip')}
              </a>
            ) : null}
          </>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={reload} /> : null}

      <section className="card overflow-hidden" aria-labelledby="reports-overview-heading">
        <div className="bg-gradient-to-br from-primary-50 via-white to-blue-50/50 px-5 py-5 sm:px-6">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={data.status} label={data.status_label} />
                {data.partial ? (
                  <span className="chip bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200">
                    {t('status.partial')}
                  </span>
                ) : null}
              </div>
              <h2
                id="reports-overview-heading"
                className="mt-3 flex items-center gap-2 text-xl font-extrabold tracking-tight text-slate-900 sm:text-2xl"
              >
                <FolderGit2 className="h-5 w-5 shrink-0 text-primary-600" aria-hidden="true" />
                <span className="break-words">
                  {data.project_name || t('common.projectFallback')}
                </span>
              </h2>
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-600">
                <span className="flex items-center gap-1.5">
                  {t('dashboard.reviewId')} :{' '}
                  <span className="tech font-semibold text-slate-700" dir="ltr">
                    {reviewId}
                  </span>
                </span>
                {data.date ? (
                  <span className="flex items-center gap-1.5">
                    <CalendarDays className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {formatDate(data.date, language)}
                  </span>
                ) : null}
                {data.pr_url ? (
                  <a
                    href={data.pr_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="link inline-flex items-center gap-1.5"
                  >
                    <span className="tech" dir="ltr">PR</span>
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                ) : null}
                <Link
                  to={`/issues?review=${encodeURIComponent(reviewId)}`}
                  className="link inline-flex items-center gap-1.5"
                >
                  {t('dashboard.viewIssues')}
                </Link>
              </div>
              <div className="mt-4">
                <CountsStrip summary={data.summary || {}} />
              </div>
              {data.recommendation ? (
                <p className="mt-3 text-sm leading-relaxed text-slate-700">{data.recommendation}</p>
              ) : null}
            </div>

            <div className="w-full rounded-2xl border border-slate-200 bg-white/90 p-4 text-xs text-slate-600 shadow-soft lg:max-w-sm">
              <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500">
                <Info className="h-3.5 w-3.5" aria-hidden="true" />
                {t('reports.statusInfo')}
              </h3>
              <p className="mt-2 leading-relaxed">{t('reports.pdfNote')}</p>
              <p className="mt-2 leading-relaxed">{t('reports.jsonNote')}</p>
              {hasAnyReport ? (
                <div className="mt-3 flex flex-col gap-2">
                  <a href={pdfUrl(reviewId, 'full', language)} className="btn-primary w-full !py-2 text-xs">
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    {t('reports.downloadFullPdf')}
                  </a>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      {inProgress ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-primary-200 bg-primary-50/60 px-4 py-3.5 text-sm text-primary-900 sm:flex-row sm:items-center sm:justify-between">
          <p className="leading-relaxed">{t('newReview.resultRunning')}</p>
          <Link
            to={`/new-review?review=${encodeURIComponent(reviewId)}`}
            className="btn-primary shrink-0 !px-3.5 !py-2 text-xs"
          >
            {t('dashboard.followProgress')}
          </Link>
        </div>
      ) : null}

      {data.job_status === 'error' && data.error?.message ? (
        <div className="flex items-start gap-2.5 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <p className="leading-relaxed">{data.error.message}</p>
        </div>
      ) : null}

      <div className="space-y-5">
        {reports.map((section, index) => (
          <ReportSection
            key={section.key}
            section={section}
            index={index}
            total={reports.length}
            reviewId={reviewId}
            language={language}
          />
        ))}
      </div>
    </div>
  );
}
