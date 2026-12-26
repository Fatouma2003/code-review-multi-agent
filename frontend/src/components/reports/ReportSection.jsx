import { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  Download,
  ExternalLink,
  FileCode2,
  FileText,
  Info,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { jsonDownloadUrl, pdfUrl } from '../../services/api';
import SeverityBadge from '../common/SeverityBadge';
import StatusBadge from '../common/StatusBadge';
import IssueCard from '../issues/IssueCard';
import CoverageBlock from './CoverageBlock';
import TechnicalDetails from './TechnicalDetails';

function CountChip({ label, value, tone = 'slate' }) {
  const tones = {
    rose: 'bg-rose-50 text-rose-700 ring-rose-200',
    amber: 'bg-amber-50 text-amber-800 ring-amber-200',
    sky: 'bg-sky-50 text-sky-700 ring-sky-200',
    emerald: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
    primary: 'bg-primary-50 text-primary-700 ring-primary-200',
    slate: 'bg-slate-100 text-slate-600 ring-slate-200',
  };
  return (
    <span className={`chip ring-1 ring-inset ${tones[tone] || tones.slate}`}>
      {label} <span className="tabular-nums">{value}</span>
    </span>
  );
}

const SCOPE_LABEL_KEYS = {
  all_findings: 'reports.countsScopeAll',
  report_findings: 'reports.countsScopeReport',
  correlated_findings: 'reports.countsScopeCorrelated',
};

function resolveStatus(issue) {
  if (['new', 'modified', 'fixed', 'existing', 'unknown'].includes(issue.status)) {
    return issue.status;
  }
  if (issue.scope === 'active') return 'new';
  if (['fixed', 'existing', 'unknown'].includes(issue.scope)) return issue.scope;
  return 'unknown';
}

export default function ReportSection({
  section,
  index,
  reviewId,
  language,
  total = 5,
}) {
  const { t } = useTranslation();
  const [showFindings, setShowFindings] = useState(false);

  const isError = section.status === 'error';
  const available = !['missing', 'error', 'unavailable'].includes(section.status);
  const counts = section.counts || {};
  const statusCounts = section.status_counts || counts;
  const findings = Array.isArray(section.findings) ? section.findings : [];
  const files = Array.isArray(section.files) ? section.files : [];
  const recommendations = Array.isArray(section.recommendations) ? section.recommendations : [];
  const keyRisks = Array.isArray(section.key_risks) ? section.key_risks : [];
  const strengths = Array.isArray(section.strengths) ? section.strengths : [];
  const globalCounts = section.global_counts || null;

  const badgeStatus =
    section.status === 'available'
      ? 'done'
      : section.status === 'partial'
        ? 'partial'
        : isError
          ? 'failed'
          : 'unavailable';
  const badgeLabel =
    section.status_label ||
    (section.status === 'available'
      ? t('reports.statusAvailable')
      : section.status === 'partial'
        ? t('reports.reportPartialHint')
        : isError
          ? t('reports.statusError')
          : t('reports.statusMissing'));

  const scopeLabelKey = SCOPE_LABEL_KEYS[section.counts_scope] || null;
  const showDecision =
    section.key === 'synthesis' ||
    (section.key === 'global' &&
      (section.decision_label ||
        section.risk_label ||
        keyRisks.length > 0 ||
        strengths.length > 0));

  return (
    <section
      id={`report-${section.key}`}
      className="card scroll-mt-24 p-5 sm:p-6"
      data-report={section.key}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-700">
            <FileText className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
              {t('reports.sectionOf', { index: index + 1, total })}
            </p>
            <h2 className="mt-0.5 text-lg font-extrabold tracking-tight text-slate-900 sm:text-xl">
              {section.title}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">{section.description}</p>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <StatusBadge status={badgeStatus} label={badgeLabel} />
          {section.agent_status_label ? (
            <span
              className={`chip ring-1 ring-inset ${
                section.agent_status === 'completed'
                  ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                  : 'bg-amber-50 text-amber-800 ring-amber-200'
              }`}
            >
              {section.agent_status_label}
            </span>
          ) : null}
        </div>
      </div>

      {available ? (
        <>
          <div className="mt-5 space-y-4">
            <div className="rounded-2xl border border-slate-200/80 bg-slate-50/70 p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                {t('reports.summary')}
              </h3>
              <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-800">
                {section.summary || t('reports.securitySummaryFallback')}
              </p>
              {section.source_summary && section.source_summary !== section.summary ? (
                <p className="mt-2 text-xs italic leading-relaxed text-slate-500">
                  {t('reports.originalNote')} {section.source_summary}
                </p>
              ) : null}
            </div>

            {section.derived ? (
              <p className="flex items-start gap-2 rounded-xl border border-primary-200 bg-primary-50/60 px-3.5 py-2.5 text-xs leading-relaxed text-primary-900">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {t('reports.derivedReport')}
              </p>
            ) : null}

            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CountChip label={t('severity.critical')} value={counts.critical || 0} tone="rose" />
                <CountChip label={t('severity.important')} value={counts.important || 0} tone="amber" />
                <CountChip label={t('severity.remark')} value={counts.remarks || 0} tone="sky" />
                <CountChip label={t('issues.statusNew')} value={statusCounts.new || 0} tone="primary" />
                <CountChip label={t('issues.statusModified')} value={statusCounts.modified || 0} tone="sky" />
                <CountChip label={t('issues.fixedBadge')} value={statusCounts.fixed ?? counts.fixed ?? 0} tone="emerald" />
                <CountChip label={t('issues.existingBadge')} value={statusCounts.existing ?? counts.existing ?? 0} />
                <CountChip
                  label={t('finding.unknown')}
                  value={statusCounts.unknown ?? statusCounts.unknown_scope ?? counts.unknown_scope ?? 0}
                />
                <CountChip label={t('reports.activeCount')} value={counts.total || 0} />
                <CountChip
                  label={t('reports.findingsCount')}
                  value={counts.all ?? findings.length}
                />
              </div>
              {scopeLabelKey ? (
                <p
                  className="mt-2 text-[11px] leading-relaxed text-slate-500"
                  data-counts-scope={section.counts_scope}
                >
                  {t('reports.countsScope')} : {t(scopeLabelKey)}
                </p>
              ) : null}
              {globalCounts ? (
                <p
                  className="mt-1 text-[11px] leading-relaxed text-slate-500"
                  data-global-counts="true"
                >
                  {t('reports.globalCounts')} :{' '}
                  {t('reports.countsLine', {
                    active: globalCounts.total || 0,
                    fixed: globalCounts.fixed || 0,
                    existing: globalCounts.existing || 0,
                  })}{' '}
                  · {globalCounts.all || 0} {t('reports.findingsCount')}
                </p>
              ) : null}
            </div>

            {section.coverage ? (
              <CoverageBlock coverage={section.coverage} showHeading />
            ) : null}
          </div>

          {showDecision ? (
            <div className="mt-5 grid gap-4 md:grid-cols-2">
              <div className="rounded-2xl border border-slate-200/80 bg-white p-4">
                <div className="flex flex-wrap items-center gap-2">
                  {section.decision_label ? (
                    <span className="chip bg-primary-50 text-primary-800 ring-1 ring-inset ring-primary-200">
                      {t('reports.decision')} : {section.decision_label}
                    </span>
                  ) : null}
                  {section.risk_label ? (
                    <span className="chip bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-200">
                      {t('reports.risk')} : {section.risk_label}
                    </span>
                  ) : null}
                </div>
                {keyRisks.length > 0 ? (
                  <div className="mt-3">
                    <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500">
                      <ShieldAlert className="h-3.5 w-3.5 text-rose-500" aria-hidden="true" />
                      {t('reports.keyRisks')}
                    </h3>
                    <ul className="mt-1.5 list-disc space-y-1 ps-5 text-sm leading-relaxed text-slate-700">
                      {keyRisks.map((risk, i) => (
                        <li key={i}>{risk}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
              <div className="rounded-2xl border border-emerald-100 bg-emerald-50/40 p-4">
                <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-emerald-800">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('reports.strengths')}
                </h3>
                {strengths.length > 0 ? (
                  <ul className="mt-1.5 list-disc space-y-1 ps-5 text-sm leading-relaxed text-emerald-950">
                    {strengths.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1.5 text-sm text-emerald-900/70">{t('common.noData')}</p>
                )}
              </div>
            </div>
          ) : null}

          {section.partial || section.translation_note ? (
            <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <TriangleAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
              {section.partial ? <span>{t('reports.reportPartialHint')}</span> : null}
              {section.translation_note ? (
                <span className="italic">{section.translation_note}</span>
              ) : null}
            </div>
          ) : null}

          <div className="mt-5 flex flex-wrap items-center gap-2">
            <a
              href={pdfUrl(reviewId, section.key, language)}
              className="btn-primary !px-3.5 !py-2 text-xs"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              {t('reports.downloadSectionPdf')}
            </a>
            <a
              href={pdfUrl(reviewId, section.key, language, true)}
              target="_blank"
              rel="noopener noreferrer"
              className="btn-secondary !px-3.5 !py-2 text-xs"
            >
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
              {t('reports.openPdf')}
            </a>
            <a
              href={jsonDownloadUrl(reviewId, section.key)}
              download
              className="btn-secondary !px-3.5 !py-2 text-xs"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              {t('reports.downloadJson')}
            </a>
          </div>

          {findings.length > 0 ? (
            <div className="mt-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-bold text-slate-900">
                  {t('reports.findingsPreview')}
                  <span className="ms-1.5 text-xs font-semibold text-slate-500">
                    ({findings.length})
                  </span>
                </h3>
                <button
                  type="button"
                  onClick={() => setShowFindings((value) => !value)}
                  aria-expanded={showFindings}
                  className="btn-ghost !px-2.5 !py-1.5 text-xs"
                >
                  {showFindings ? t('reports.collapseSection') : t('reports.expandSection')}
                  <ChevronDown
                    className={`h-4 w-4 transition-transform ${showFindings ? 'rotate-180' : ''}`}
                    aria-hidden="true"
                  />
                </button>
              </div>

              {!showFindings ? (
                <ul className="mt-3 space-y-2">
                  {findings.map((finding) => {
                    const status = resolveStatus(finding);
                    return (
                      <li
                        key={`${finding.report_type}-${finding.id}-${finding.file}-${finding.line}`}
                        className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm"
                        data-finding-id={finding.id}
                        data-finding-status={status}
                      >
                        <span className="tech rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold text-slate-600" dir="ltr">
                          #{finding.id}
                        </span>
                        <SeverityBadge severity={finding.severity} />
                        <span className="chip bg-slate-100 text-slate-600">
                          {finding.status_label || t(`finding.${status}`)}
                        </span>
                        <span className="min-w-0 flex-1 font-semibold text-slate-800">
                          {finding.title}
                        </span>
                        {finding.file ? (
                          <span className="tech max-w-full break-all text-xs text-slate-500" dir="ltr">
                            {finding.file}
                            {finding.line ? `:${finding.line}` : ''}
                          </span>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <div className="mt-3 space-y-3">
                  {findings.map((finding) => (
                    <IssueCard
                      key={`${finding.report_type}-${finding.id}-${finding.file}-${finding.line}`}
                      issue={finding}
                    />
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p className="mt-5 flex items-center gap-2 rounded-xl bg-emerald-50 px-3 py-2.5 text-sm font-medium text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              {t('dashboard.noActiveIssues')}
            </p>
          )}
        </>
      ) : (
        <div
          className={`mt-5 flex items-start gap-3 rounded-2xl border px-4 py-4 text-sm ${
            isError
              ? 'border-rose-200 bg-rose-50 text-rose-800'
              : 'border-slate-200 bg-slate-50 text-slate-600'
          }`}
        >
          {isError ? (
            <XCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          ) : (
            <FileCode2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          )}
          <div>
            <p className="font-semibold">
              {isError ? t('reports.reportErrorHint') : t('reports.reportUnavailable')}
            </p>
            {!isError ? (
              <p className="mt-1 text-xs leading-relaxed opacity-80">
                {t('reports.reportUnavailableHint')}
              </p>
            ) : null}
          </div>
        </div>
      )}

      {available ? (
        <div className="mt-5 grid gap-5 border-t border-slate-100 pt-5 lg:grid-cols-2">
          <div className="min-w-0">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <FileCode2 className="h-4 w-4 text-slate-400" aria-hidden="true" />
              {t('reports.files')}
              <span className="text-xs font-semibold text-slate-500">({files.length})</span>
            </h3>
            {files.length > 0 ? (
              <ul className="mt-2 space-y-1.5">
                {files.map((file) => (
                  <li
                    key={file}
                    className="tech break-all rounded-lg bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
                    dir="ltr"
                  >
                    {file}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-slate-500">{t('reports.noFiles')}</p>
            )}
          </div>

          <div className="min-w-0">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Sparkles className="h-4 w-4 text-slate-400" aria-hidden="true" />
              {t('reports.recommendations')}
              <span className="text-xs font-semibold text-slate-500">
                ({recommendations.length})
              </span>
            </h3>
            {recommendations.length > 0 ? (
              <ul className="mt-2 space-y-1.5 text-sm leading-relaxed text-slate-700">
                {recommendations.map((item, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary-500" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-slate-500">{t('reports.noRecommendations')}</p>
            )}
            {language !== 'fr' && recommendations.length > 0 ? (
              <p className="mt-2 text-[11px] italic text-slate-400">{t('reports.originalNote')}</p>
            ) : null}
          </div>
        </div>
      ) : null}

      {available ? (
        <TechnicalDetails
          technical={section.technical}
          reviewId={reviewId}
          reportType={section.key}
          codeExcerpts={section.code_excerpts || []}
        />
      ) : null}
    </section>
  );
}
