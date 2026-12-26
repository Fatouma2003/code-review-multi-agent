import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  FileText,
  FlaskConical,
  FolderGit2,
  Gauge,
  GitPullRequest,
  ListChecks,
  Play,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import CountsStrip from '../components/dashboard/CountsStrip';
import EmptyState from '../components/common/EmptyState';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import StatusBadge from '../components/common/StatusBadge';
import NotificationSection from '../components/notifications/NotificationSection';
import NotificationStatus from '../components/notifications/NotificationStatus';
import StageProgress from '../components/review/StageProgress';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { createReview, getConfig, getErrorMessage, getReviewStatus, precheckReview } from '../services/api';
import { formatDate } from '../utils/format';
import { getPreferences } from '../utils/preferences';
import { isValidEmail, isValidGitHubPrUrl, isValidWorkspace } from '../utils/validation';

const TASK_LABEL_KEYS = {
  cls: 'evaluation.taskCls',
  msg: 'evaluation.taskMsg',
  ref: 'evaluation.taskRef',
  swebench: 'evaluation.taskSwebench',
};

const TERMINAL_JOB_STATUSES = new Set(['done', 'error']);
const PENDING_NOTIFICATION_STATUSES = new Set(['pending', 'in_progress', 'running', 'sending']);

function notificationStillPending(notification) {
  if (!notification || !notification.requested) return false;
  return PENDING_NOTIFICATION_STATUSES.has(notification.status);
}

function isTerminalStatus(data) {
  if (!data) return false;
  if (!TERMINAL_JOB_STATUSES.has(data.status)) return false;
  return !notificationStillPending(data.notification);
}

function jobNoteKey(status) {
  if (status === 'queued') return 'newReview.queueNote';
  if (status === 'running') return 'newReview.runningNote';
  if (status === 'done') return 'newReview.doneNote';
  if (status === 'error') return 'newReview.errorNote';
  return '';
}

export default function NewReviewPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const { user } = useAuth();
  const accountEmail = user?.email || '';
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const reviewId = (searchParams.get('review') || '').trim();
  const pageTitle = reviewId ? t('newReview.progressTitle') : t('newReview.title');
  usePageTitle(pageTitle);

  const prefs = useMemo(() => getPreferences(), []);
  const [config, setConfig] = useState(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [configError, setConfigError] = useState('');

  const [prUrl, setPrUrl] = useState('');
  const [workspace, setWorkspace] = useState('');
  const [budget, setBudget] = useState('');
  const [noLlm, setNoLlm] = useState(false);
  const [runDatasets, setRunDatasets] = useState(false);
  const [notifyEnabled, setNotifyEnabled] = useState(false);
  const [notifyEmail, setNotifyEmail] = useState(
    accountEmail || (prefs.preferEmail ? prefs.email : ''),
  );
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [submitErrorCode, setSubmitErrorCode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [precheck, setPrecheck] = useState(null);
  const [prechecking, setPrechecking] = useState(false);

  const [statusData, setStatusData] = useState(null);
  const [statusLoading, setStatusLoading] = useState(false);
  const [statusError, setStatusError] = useState('');
  const [statusErrorCode, setStatusErrorCode] = useState('');
  const [terminal, setTerminal] = useState(false);
  const statusRef = useRef(null);

  const loadConfig = useCallback(async () => {
    setConfigLoading(true);
    setConfigError('');
    try {
      const payload = await getConfig(language);
      setConfig(payload);
    } catch (err) {
      setConfigError(getErrorMessage(err, t));
    } finally {
      setConfigLoading(false);
    }
  }, [language, t]);

  useEffect(() => {
    let active = true;
    setConfigLoading(true);
    setConfigError('');
    getConfig(language)
      .then((payload) => {
        if (active) setConfig(payload);
      })
      .catch((err) => {
        if (active) setConfigError(getErrorMessage(err, t));
      })
      .finally(() => {
        if (active) setConfigLoading(false);
      });
    return () => {
      active = false;
    };
  }, [language, t]);

  useEffect(() => {
    if (accountEmail) setNotifyEmail(accountEmail);
  }, [accountEmail]);

  useEffect(() => {
    if (!reviewId) {
      setStatusData(null);
      setStatusError('');
      setStatusErrorCode('');
      setTerminal(false);
      setStatusLoading(false);
      return undefined;
    }
    let cancelled = false;
    let timer = null;
    setStatusData(null);
    setStatusError('');
    setStatusErrorCode('');
    setTerminal(false);
    setStatusLoading(true);
    statusRef.current = null;

    const tick = async () => {
      try {
        const data = await getReviewStatus(reviewId, language);
        if (cancelled) return;
        statusRef.current = data;
        setStatusData(data);
        setStatusError('');
        setStatusErrorCode('');
        setStatusLoading(false);
        if (isTerminalStatus(data)) {
          setTerminal(true);
          return;
        }
        timer = setTimeout(tick, 1500);
      } catch (err) {
        if (cancelled) return;
        setStatusLoading(false);
        const code = err?.code || '';
        setStatusErrorCode(code);
        setStatusError(getErrorMessage(err, t));
        if (code === 'review_not_found' || code === 'invalid_review_id' || err?.status === 404 || err?.status === 400) {
          setTerminal(true);
          return;
        }
        timer = setTimeout(tick, 2500);
      }
    };
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [reviewId, language, t]);

  const maxBudget = config?.max_llm_calls_limit || 10000;
  const defaultBudget = config?.max_llm_calls_default || 20;
  const datasetEnabled = config ? config.dataset_pipeline_enabled !== false : true;
  const smtpConfigured = Boolean(config?.features?.notifications);

  useEffect(() => {
    if (!config || smtpConfigured) return;
    setNotifyEnabled(false);
    setFieldErrors((current) => {
      if (!current.email) return current;
      const next = { ...current };
      delete next.email;
      return next;
    });
  }, [config, smtpConfigured]);

  const validateForm = () => {
    const errors = {};
    const trimmedUrl = prUrl.trim();
    if (!trimmedUrl) {
      errors.prUrl = t('errors.missing_pr_url');
    } else if (!isValidGitHubPrUrl(trimmedUrl)) {
      errors.prUrl = t('errors.invalid_pr_url');
    }
    if (workspace.trim() && !isValidWorkspace(workspace)) {
      errors.workspace = t('errors.invalid_workspace');
    }
    if (budget.trim() !== '') {
      const parsed = Number(budget.trim());
      if (!/^\d+$/.test(budget.trim()) || parsed < 1 || parsed > maxBudget) {
        errors.budget = t('errors.invalid_max_llm_calls');
      }
    }
    if (notifyEnabled && smtpConfigured && !isValidEmail(accountEmail || notifyEmail)) {
      errors.email = t('notification.invalidEmail');
    }
    setFieldErrors(errors);
    return errors;
  };

  const buildPayload = () => ({
    pr_url: prUrl.trim(),
    workspace_name: workspace.trim() || null,
    max_llm_calls: budget.trim() === '' ? null : Number(budget.trim()),
    no_llm: noLlm,
    run_datasets: datasetEnabled ? runDatasets : false,
    notify_email:
      notifyEnabled && smtpConfigured ? (accountEmail || notifyEmail.trim()) : null,
  });

  const launchReview = async (payload) => {
    setSubmitting(true);
    setSubmitError('');
    setSubmitErrorCode('');
    try {
      const created = await createReview(payload, language);
      navigate(`/new-review?review=${encodeURIComponent(created.id)}`);
    } catch (err) {
      setSubmitErrorCode(err?.code || '');
      setSubmitError(getErrorMessage(err, t));
      if (err?.status === 409) {
        setSubmitErrorCode('review_conflict');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSubmitError('');
    setSubmitErrorCode('');
    const errors = validateForm();
    if (Object.keys(errors).length > 0) return;
    const payload = buildPayload();
    setPrechecking(true);
    try {
      const result = await precheckReview(payload, language);
      if (result?.ready) {
        setPrecheck(result);
      } else {
        const code = result?.error?.code || '';
        setSubmitErrorCode(code);
        setSubmitError(result?.error?.message || t('newReview.precheckFailed'));
      }
    } catch (err) {
      setSubmitErrorCode(err?.code || '');
      setSubmitError(getErrorMessage(err, t));
    } finally {
      setPrechecking(false);
    }
  };

  const handleDirectLaunch = async (event) => {
    if (event?.preventDefault) event.preventDefault();
    setSubmitError('');
    setSubmitErrorCode('');
    const errors = validateForm();
    if (Object.keys(errors).length > 0) return;
    await launchReview(buildPayload());
  };

  const resetFormErrors = (field) => {
    setFieldErrors((current) => {
      if (!current[field]) return current;
      const next = { ...current };
      delete next[field];
      return next;
    });
  };

  if (reviewId) {
    const data = statusData;
    const jobStatus = data?.status || '';
    const isDone = jobStatus === 'done';
    const isError = jobStatus === 'error';
    const isRunning = jobStatus === 'queued' || jobStatus === 'running';
    const effectiveStatus =
      isDone || isError ? data?.overall_status || jobStatus : jobStatus;
    const effectiveLabel =
      isDone || isError ? data?.overall_status_label || data?.status_label : data?.status_label;
    const dataset = data?.dataset;

    return (
      <div className="space-y-6">
        <PageHeader
          title={t('newReview.progressTitle')}
          subtitle={t('newReview.progressSubtitle')}
          actions={
            <Link to="/new-review" className="btn-secondary">
              <Play className="h-4 w-4" aria-hidden="true" />
              {t('newReview.newAnalysis')}
            </Link>
          }
        />

        {statusError && !data ? (
          <>
            <ErrorBanner message={statusError} />
            <EmptyState
              icon={ShieldAlert}
              title={t('errors.review_not_found')}
              text={t('newReview.resultError')}
              action={
                <Link to="/new-review" className="btn-primary">
                  {t('newReview.backToForm')}
                </Link>
              }
            />
          </>
        ) : null}

        {statusError && data ? <ErrorBanner message={statusError} /> : null}

        {statusLoading && !data ? <LoadingState text={t('newReview.progressSubtitle')} /> : null}

        {data ? (
          <>
            <section className="card p-5 sm:p-6" aria-labelledby="review-progress-heading">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={effectiveStatus} label={effectiveLabel} />
                    {data.partial ? (
                      <span className="chip bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200">
                        {t('status.partial')}
                      </span>
                    ) : null}
                    {isDone && data.status !== data.overall_status ? (
                      <span className="chip bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">
                        {t('newReview.stagesNote')}
                      </span>
                    ) : null}
                  </div>
                  <h2
                    id="review-progress-heading"
                    className="mt-3 flex items-center gap-2 text-xl font-extrabold tracking-tight text-slate-900 sm:text-2xl"
                  >
                    <FolderGit2 className="h-5 w-5 shrink-0 text-primary-600" aria-hidden="true" />
                    <span className="break-words">
                      {data.project_name || t('common.projectFallback')}
                    </span>
                  </h2>
                  <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                    <span>
                      {t('newReview.reviewId')} :{' '}
                      <span className="tech font-semibold text-slate-700" dir="ltr">
                        {data.id}
                      </span>
                    </span>
                    {data.finished_at || data.created_at ? (
                      <span>{formatDate(data.finished_at || data.created_at, language)}</span>
                    ) : null}
                    {data.project?.pr_url ? (
                      <a
                        href={data.project.pr_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="link inline-flex items-center gap-1"
                      >
                        <span className="tech" dir="ltr">
                          PR
                        </span>
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      </a>
                    ) : null}
                  </div>
                  {jobNoteKey(jobStatus) ? (
                    <p className="mt-2 text-sm leading-relaxed text-slate-600">
                      {t(jobNoteKey(jobStatus))}
                    </p>
                  ) : null}
                </div>
              </div>

              {isError && data.error?.message ? (
                <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <div>
                    <p className="font-semibold">{t('newReview.resultError')}</p>
                    <p className="mt-0.5 text-xs leading-relaxed">{data.error.message}</p>
                  </div>
                </div>
              ) : null}

              {isDone ? (
                <div className="mt-5 rounded-2xl border border-primary-100 bg-primary-50/40 p-4">
                  <div className="flex items-start gap-2.5">
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-bold text-slate-900">
                        {data.partial ? t('newReview.resultPartial') : t('newReview.resultReady')}
                      </p>
                      {data.partial ? (
                        <p className="mt-1 text-xs leading-relaxed text-amber-800">
                          {t('newReview.partialNote')}
                        </p>
                      ) : null}
                      <div className="mt-3">
                        <CountsStrip summary={data.summary || {}} />
                      </div>
                      {data.recommendation ? (
                        <p className="mt-3 text-sm leading-relaxed text-slate-700">
                          {data.recommendation}
                        </p>
                      ) : null}
                      <div className="mt-4 flex flex-wrap items-center gap-2">
                        <Link
                          to={`/issues?review=${encodeURIComponent(data.id)}`}
                          className="btn-primary !px-3.5 !py-2 text-xs"
                        >
                          {t('newReview.viewIssues')}
                          <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
                        </Link>
                        <Link
                          to={`/reports?review=${encodeURIComponent(data.id)}`}
                          className="btn-secondary !px-3.5 !py-2 text-xs"
                        >
                          <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                          {t('newReview.viewReports')}
                        </Link>
                      </div>
                    </div>
                  </div>
                </div>
              ) : null}
            </section>

            <section className="card p-5 sm:p-6" aria-labelledby="stages-heading">
              <div className="mb-4 flex items-center justify-between gap-3">
                <h2 id="stages-heading" className="flex items-center gap-2 text-base font-bold text-slate-900">
                  <ListChecks className="h-4 w-4 text-primary-600" aria-hidden="true" />
                  {t('newReview.progressTitle')}
                </h2>
                {isRunning ? (
                  <span className="chip bg-primary-50 text-primary-700 ring-1 ring-inset ring-primary-200">
                    {t('stageStatus.running')}
                  </span>
                ) : null}
              </div>
              <StageProgress stages={data.stages || []} progress={data.progress} />
              <p className="mt-3 text-xs leading-relaxed text-slate-500">
                {t('newReview.stagesNote')}
              </p>
            </section>

            <div className="grid gap-5 lg:grid-cols-2">
              <section className="card-soft p-4 sm:p-5" aria-labelledby="notification-status-heading">
                <h2 id="notification-status-heading" className="mb-3 text-sm font-bold text-slate-900">
                  {t('notification.statusTitle')}
                </h2>
                <NotificationStatus notification={data.notification} />
                <p className="mt-2 text-xs leading-relaxed text-slate-500">
                  {t('newReview.emailLanguageNote')}
                </p>
              </section>

              {dataset?.requested ? (
                <section className="card-soft p-4 sm:p-5" aria-labelledby="dataset-status-heading">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2
                      id="dataset-status-heading"
                      className="flex items-center gap-1.5 text-sm font-bold text-slate-900"
                    >
                      <FlaskConical className="h-4 w-4 text-primary-600" aria-hidden="true" />
                      {t('newReview.datasetTitle')}
                    </h2>
                    <StatusBadge status={dataset.status} label={dataset.status_label} />
                  </div>
                  {dataset.tasks && dataset.tasks.length > 0 ? (
                    <ul className="mt-3 space-y-2">
                      {dataset.tasks.map((task, index) => (
                        <li
                          key={`${task.kind || 'task'}-${task.report_id || index}`}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                        >
                          <div className="min-w-0">
                            <p className="font-semibold text-slate-800">
                              {TASK_LABEL_KEYS[task.kind]
                                ? t(TASK_LABEL_KEYS[task.kind])
                                : t('evaluation.taskUnknown')}
                            </p>
                            {task.report_id ? (
                              <p className="tech truncate text-[11px] text-slate-500" dir="ltr">
                                {task.report_id}
                              </p>
                            ) : null}
                          </div>
                          <StatusBadge status={task.status} />
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-xs text-slate-500">{t('common.noData')}</p>
                  )}
                  {dataset.error ? (
                    <p className="mt-2 text-xs font-medium text-rose-700">{dataset.error}</p>
                  ) : null}
                  <p className="mt-2 text-xs leading-relaxed text-slate-500">
                    {t('newReview.datasetNote')}
                  </p>
                </section>
              ) : (
                <section className="card-soft flex flex-col justify-center p-4 text-sm text-slate-500 sm:p-5">
                  <p className="flex items-center gap-2">
                    <FlaskConical className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    {t('newReview.datasetNotRequested')}
                  </p>
                </section>
              )}
            </div>

            {terminal && isRunning ? (
              <p className="flex items-center gap-2 text-xs text-slate-500">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                {t('newReview.stagesNote')}
              </p>
            ) : null}
          </>
        ) : null}
      </div>
    );
  }

  if (precheck?.ready) {
    const submission = precheck.submission || {};
    const pr = precheck.pull_request || precheck.metadata || {};
    const repository = precheck.repository || {};
    const checks = Array.isArray(precheck.checks) ? precheck.checks : [];
    const warnings = Array.isArray(precheck.warnings) ? precheck.warnings : [];
    const checkLabelKeys = {
      url_format: 'newReview.checkUrlFormat',
      repository_access: 'newReview.checkRepositoryAccess',
      pull_request_exists: 'newReview.checkPullRequestExists',
    };
    const checkStatusLabels = {
      ok: t('newReview.checkOk'),
      error: t('newReview.checkError'),
      unavailable: t('newReview.checkUnavailable'),
    };
    const warningMessages = {
      pr_not_open: t('newReview.warningPrNotOpen'),
      smtp_not_configured: t('newReview.warningSmtpNotConfigured'),
    };
    const notifyValue = submission.notify_email || null;

    return (
      <div className="space-y-6">
        <PageHeader title={t('newReview.title')} subtitle={t('newReview.subtitle')} />

        <section className="card p-5 sm:p-6" aria-labelledby="precheck-confirm-heading">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
              <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h2 id="precheck-confirm-heading" className="text-base font-bold text-slate-900 sm:text-lg">
                {t('newReview.confirmTitle')}
              </h2>
              <p className="mt-1 text-sm leading-relaxed text-slate-600">
                {t('newReview.confirmSubtitle')}
              </p>
            </div>
          </div>

          <div className="mt-5 grid gap-5 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                {t('newReview.repositoryLabel')}
              </h3>
              <dl className="mt-3 space-y-2.5 text-sm">
                <div>
                  <dt className="text-xs text-slate-500">{t('newReview.prTitle')}</dt>
                  <dd className="mt-0.5 font-semibold text-slate-900">{pr.title || t('common.noData')}</dd>
                </div>
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  <div>
                    <dt className="text-xs text-slate-500">{t('newReview.repositoryLabel')}</dt>
                    <dd className="tech mt-0.5 text-slate-800" dir="ltr">
                      {repository.full_name || precheck.pr_url}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-slate-500">{t('newReview.prState')}</dt>
                    <dd className="mt-0.5 text-slate-800">{pr.state || t('common.unknown')}</dd>
                  </div>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t('newReview.branches')}</dt>
                  <dd className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-700">
                    <span className="font-semibold">{t('newReview.baseBranch')}</span>
                    <code className="tech rounded bg-white px-1.5 py-0.5 ring-1 ring-slate-200" dir="ltr">
                      {pr.base_branch || '—'}
                    </code>
                    <span className="font-semibold">{t('newReview.headBranch')}</span>
                    <code className="tech rounded bg-white px-1.5 py-0.5 ring-1 ring-slate-200" dir="ltr">
                      {pr.head_branch || '—'}
                    </code>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t('newReview.prUrl')}</dt>
                  <dd className="mt-0.5">
                    <a
                      href={pr.html_url || precheck.pr_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="link inline-flex items-center gap-1 break-all text-xs"
                      dir="ltr"
                    >
                      {pr.html_url || precheck.pr_url}
                      <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    </a>
                  </dd>
                </div>
              </dl>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                {t('newReview.summaryTitle')}
              </h3>
              <ul className="mt-3 space-y-2 text-sm text-slate-700">
                <li>
                  {submission.workspace_name
                    ? `${t('newReview.workspace')} : ${submission.workspace_name}`
                    : t('newReview.workspaceDefault')}
                </li>
                <li>
                  {submission.max_llm_calls
                    ? `${t('newReview.budget')} : ${submission.max_llm_calls}`
                    : t('newReview.budgetDefault', { value: defaultBudget })}
                </li>
                <li>{submission.no_llm ? t('newReview.noLlmYes') : t('newReview.noLlmNo')}</li>
                <li>{submission.run_datasets ? t('newReview.datasetsYes') : t('newReview.datasetsNo')}</li>
                <li>
                  {notifyValue
                    ? t('newReview.notifyYes', { email: notifyValue })
                    : t('newReview.notifyNo')}
                </li>
              </ul>
              {notifyValue && precheck.notification?.configured ? (
                <p className="mt-3 rounded-xl bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                  {t('newReview.notificationReady')}
                </p>
              ) : null}
            </div>
          </div>

          <div className="mt-5 grid gap-5 lg:grid-cols-2">
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                {t('newReview.checksTitle')}
              </h3>
              <ul className="mt-2 space-y-2">
                {checks.map((check) => (
                  <li
                    key={check.key}
                    className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                  >
                    <span className="font-medium text-slate-700">
                      {checkLabelKeys[check.key] ? t(checkLabelKeys[check.key]) : check.key}
                    </span>
                    <span
                      className={`chip ring-1 ring-inset ${
                        check.status === 'ok'
                          ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                          : check.status === 'error'
                            ? 'bg-rose-50 text-rose-700 ring-rose-200'
                            : 'bg-slate-100 text-slate-600 ring-slate-200'
                      }`}
                    >
                      {checkStatusLabels[check.status] || check.status}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
            {warnings.length > 0 ? (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs leading-relaxed text-amber-900">
                <p className="flex items-center gap-1.5 font-bold">
                  <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {t('newReview.checksTitle')}
                </p>
                <ul className="mt-2 list-disc space-y-1 ps-5">
                  {warnings.map((code) => (
                    <li key={code}>{warningMessages[code] || code}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          {submitError ? (
            <div className="mt-5 space-y-3">
              <ErrorBanner message={submitError} />
              {submitErrorCode === 'review_conflict' ? (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3.5 text-sm text-amber-900">
                  <p className="font-semibold">{t('newReview.activeExistingTitle')}</p>
                  <p className="mt-1 text-xs leading-relaxed">{t('newReview.activeExistingText')}</p>
                  <Link to="/history" className="link mt-2 inline-flex text-xs">
                    {t('nav.history')}
                    <ArrowRight className="ms-1 h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
                  </Link>
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
            <button
              type="button"
              onClick={() => launchReview(buildPayload())}
              disabled={submitting}
              className="btn-primary sm:w-auto"
            >
              {submitting ? (
                <>
                  <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" />
                  {t('newReview.submitting')}
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" aria-hidden="true" />
                  {t('newReview.confirmLaunch')}
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => {
                setPrecheck(null);
                setSubmitError('');
                setSubmitErrorCode('');
              }}
              disabled={submitting}
              className="btn-secondary sm:w-auto"
            >
              {t('newReview.modify')}
            </button>
            <Link to="/" className="btn-ghost sm:w-auto">
              {t('common.cancel')}
            </Link>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader title={t('newReview.title')} subtitle={t('newReview.subtitle')} />

      {configError ? <ErrorBanner message={configError} onRetry={loadConfig} /> : null}

      <form onSubmit={handleSubmit} noValidate className="space-y-5">
        <section className="card p-5 sm:p-6" aria-labelledby="review-form-heading">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
              <GitPullRequest className="h-5 w-5" aria-hidden="true" />
            </div>
            <h2 id="review-form-heading" className="text-base font-bold text-slate-900">
              {t('newReview.formTitle')}
            </h2>
          </div>

          {Object.keys(fieldErrors).length > 0 ? (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              {t('newReview.validationTitle')}
            </div>
          ) : null}

          <div className="space-y-4">
            <div>
              <label htmlFor="pr-url" className="field-label">
                {t('newReview.prUrl')}
              </label>
              <div className="relative">
                <GitPullRequest
                  className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  id="pr-url"
                  name="pr_url"
                  type="url"
                  inputMode="url"
                  autoComplete="off"
                  dir="ltr"
                  value={prUrl}
                  onChange={(event) => {
                    setPrUrl(event.target.value);
                    resetFormErrors('prUrl');
                  }}
                  placeholder={t('newReview.prUrlPlaceholder')}
                  aria-invalid={fieldErrors.prUrl ? 'true' : 'false'}
                  aria-describedby={fieldErrors.prUrl ? 'pr-url-error' : 'pr-url-help'}
                  className={`field-input ps-9 ${fieldErrors.prUrl ? '!border-rose-400 !ring-rose-200' : ''}`}
                />
              </div>
              {fieldErrors.prUrl ? (
                <p id="pr-url-error" role="alert" className="mt-1.5 text-xs font-medium text-rose-700">
                  {fieldErrors.prUrl}
                </p>
              ) : (
                <p id="pr-url-help" className="mt-1.5 text-xs text-slate-500">
                  {t('newReview.prUrlHelp')}
                </p>
              )}
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label htmlFor="workspace" className="field-label">
                  {t('newReview.workspace')}
                  <span className="ms-1.5 text-xs font-normal text-slate-400">
                    ({t('common.optional')})
                  </span>
                </label>
                <div className="relative">
                  <FolderGit2
                    className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                    aria-hidden="true"
                  />
                  <input
                    id="workspace"
                    name="workspace_name"
                    type="text"
                    autoComplete="off"
                    dir="ltr"
                    value={workspace}
                    onChange={(event) => {
                      setWorkspace(event.target.value);
                      resetFormErrors('workspace');
                    }}
                    placeholder={t('newReview.workspacePlaceholder')}
                    aria-invalid={fieldErrors.workspace ? 'true' : 'false'}
                    aria-describedby={fieldErrors.workspace ? 'workspace-error' : 'workspace-help'}
                    className={`field-input ps-9 ${fieldErrors.workspace ? '!border-rose-400 !ring-rose-200' : ''}`}
                  />
                </div>
                {fieldErrors.workspace ? (
                  <p id="workspace-error" role="alert" className="mt-1.5 text-xs font-medium text-rose-700">
                    {fieldErrors.workspace}
                  </p>
                ) : (
                  <p id="workspace-help" className="mt-1.5 text-xs leading-relaxed text-slate-500">
                    {t('newReview.workspaceHelp')}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="budget" className="field-label">
                  {t('newReview.budget')}
                  <span className="ms-1.5 text-xs font-normal text-slate-400">
                    ({t('common.optional')})
                  </span>
                </label>
                <div className="relative">
                  <Gauge
                    className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                    aria-hidden="true"
                  />
                  <input
                    id="budget"
                    name="max_llm_calls"
                    type="number"
                    inputMode="numeric"
                    min={1}
                    max={maxBudget}
                    step={1}
                    dir="ltr"
                    value={budget}
                    onChange={(event) => {
                      setBudget(event.target.value);
                      resetFormErrors('budget');
                    }}
                    placeholder={String(defaultBudget)}
                    aria-invalid={fieldErrors.budget ? 'true' : 'false'}
                    aria-describedby={fieldErrors.budget ? 'budget-error' : 'budget-help'}
                    disabled={noLlm}
                    className={`field-input ps-9 ${fieldErrors.budget ? '!border-rose-400 !ring-rose-200' : ''}`}
                  />
                </div>
                {fieldErrors.budget ? (
                  <p id="budget-error" role="alert" className="mt-1.5 text-xs font-medium text-rose-700">
                    {fieldErrors.budget}
                  </p>
                ) : (
                  <p id="budget-help" className="mt-1.5 text-xs leading-relaxed text-slate-500">
                    {t('newReview.budgetHelp', { value: defaultBudget })}
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="card p-5 sm:p-6" aria-labelledby="options-heading">
          <h2 id="options-heading" className="text-base font-bold text-slate-900">
            {t('newReview.optionsTitle')}
          </h2>
          <div className="mt-4 space-y-3">
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 transition hover:border-primary-200">
              <input
                type="checkbox"
                checked={noLlm}
                onChange={(event) => setNoLlm(event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-slate-300 text-primary-600 accent-primary-600 focus:ring-primary-500"
              />
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-slate-800">
                  {t('newReview.noLlm')}
                </span>
                <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
                  {t('newReview.noLlmHelp')}
                </span>
              </span>
            </label>

            <label
              className={`flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 transition ${
                datasetEnabled ? 'cursor-pointer hover:border-primary-200' : 'opacity-70'
              }`}
            >
              <input
                type="checkbox"
                checked={datasetEnabled && runDatasets}
                disabled={!datasetEnabled}
                onChange={(event) => setRunDatasets(event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-slate-300 text-primary-600 accent-primary-600 focus:ring-primary-500 disabled:cursor-not-allowed"
              />
              <span className="min-w-0">
                <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
                  <FlaskConical className="h-4 w-4 text-slate-400" aria-hidden="true" />
                  {t('newReview.runDatasets')}
                </span>
                <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
                  {datasetEnabled ? t('newReview.runDatasetsHelp') : t('newReview.datasetDisabledNote')}
                </span>
              </span>
            </label>
          </div>
        </section>

        <NotificationSection
          enabled={notifyEnabled}
          onEnabledChange={(value) => {
            setNotifyEnabled(value);
            resetFormErrors('email');
          }}
          email={notifyEmail}
          onEmailChange={(value) => {
            setNotifyEmail(value);
            resetFormErrors('email');
          }}
          error={fieldErrors.email}
          smtpConfigured={smtpConfigured}
          accountEmail={accountEmail}
          emailReadOnly={Boolean(accountEmail)}
        />

        {submitError ? (
          <div className="space-y-3">
            <ErrorBanner message={submitError} />
            {submitErrorCode === 'review_conflict' ? (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3.5 text-sm text-amber-900">
                <p className="font-semibold">{t('newReview.activeExistingTitle')}</p>
                <p className="mt-1 text-xs leading-relaxed">{t('newReview.activeExistingText')}</p>
                <Link to="/history" className="link mt-2 inline-flex text-xs">
                  {t('nav.history')}
                  <ArrowRight className="ms-1 h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3.5 text-xs leading-relaxed text-slate-700">
                <p className="font-semibold text-slate-800">{t('newReview.precheckErrorTitle')}</p>
                <p className="mt-1">{t('newReview.precheckDirectHint')}</p>
                <button
                  type="button"
                  onClick={handleDirectLaunch}
                  disabled={submitting || prechecking}
                  className="btn-secondary mt-2 !px-3 !py-1.5 text-xs"
                >
                  {t('newReview.directLaunch')}
                </button>
              </div>
            )}
          </div>
        ) : null}

        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
          <button type="submit" disabled={submitting || prechecking} className="btn-primary sm:w-auto">
            {prechecking ? (
              <>
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" />
                {t('newReview.prechecking')}
              </>
            ) : (
              <>
                <Play className="h-4 w-4" aria-hidden="true" />
                {t('newReview.precheckButton')}
              </>
            )}
          </button>
          <button
            type="button"
            onClick={handleDirectLaunch}
            disabled={submitting || prechecking}
            className="btn-secondary sm:w-auto"
          >
            {submitting ? t('newReview.submitting') : t('newReview.directLaunch')}
          </button>
          <p className="max-w-xl text-xs leading-relaxed text-slate-500">
            {t('newReview.directLaunchHint')}
          </p>
        </div>
        {configLoading ? (
          <p className="text-xs text-slate-400">{t('common.loading')}</p>
        ) : null}
      </form>
    </div>
  );
}
