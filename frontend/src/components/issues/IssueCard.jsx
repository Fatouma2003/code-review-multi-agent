import { useState } from 'react';
import {
  AlertCircle,
  ChevronDown,
  FileCode2,
  Lightbulb,
  ShieldAlert,
  ShieldCheck,
  UserRound,
  Wrench,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import SeverityBadge from '../common/SeverityBadge';

const ACCENT = {
  critical: 'border-s-rose-500',
  important: 'border-s-amber-500',
  remark: 'border-s-sky-500',
  unknown: 'border-s-slate-400',
};

const STATUS_STYLES = {
  new: 'bg-primary-50 text-primary-700 ring-primary-200',
  modified: 'bg-sky-50 text-sky-700 ring-sky-200',
  fixed: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  existing: 'bg-slate-100 text-slate-600 ring-slate-200',
  unknown: 'bg-slate-100 text-slate-600 ring-slate-200',
};

function resolveStatus(issue) {
  if (['new', 'modified', 'fixed', 'existing', 'unknown'].includes(issue.status)) {
    return issue.status;
  }
  if (issue.scope === 'active') return 'new';
  if (['fixed', 'existing', 'unknown'].includes(issue.scope)) return issue.scope;
  return 'unknown';
}

function DetailRow({ label, children }) {
  if (!children) return null;
  return (
    <div>
      <dt className="text-xs font-bold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-1 text-sm leading-relaxed text-slate-700">{children}</dd>
    </div>
  );
}

export default function IssueCard({ issue }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const severity = issue.severity || 'unknown';
  const status = resolveStatus(issue);
  const detailsId = `issue-details-${issue.report_type || 'x'}-${issue.id || 'x'}`;
  const hasOriginalRecommendation =
    issue.recommendation_original &&
    (!issue.recommendation_is_original || issue.recommendation_original !== issue.recommendation);
  const hasOriginalText =
    issue.source_description || issue.source_explanation || issue.source_impact;
  const technical = issue.agent || {};
  const hasEvidence = Boolean(issue.evidence || issue.base_state || issue.head_state);
  const statusLabel = issue.status_label || t(`finding.${status}`);

  return (
    <article
      className={`card border-s-4 p-4 sm:p-5 ${ACCENT[severity] || ACCENT.unknown}`}
      data-issue-id={issue.id}
      data-issue-status={status}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="tech rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] font-bold text-slate-600 ring-1 ring-inset ring-slate-200" dir="ltr">
          #{issue.id}
        </span>
        <SeverityBadge severity={severity} />
        <span
          className={`chip ring-1 ring-inset ${STATUS_STYLES[status] || STATUS_STYLES.unknown}`}
          data-status-badge={status}
        >
          {statusLabel}
        </span>
        {issue.domain_label ? (
          <span className="chip bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">
            {issue.domain_label}
          </span>
        ) : null}
        {issue.category_label ? (
          <span className="chip bg-white text-slate-500 ring-1 ring-inset ring-slate-200">
            {issue.category_label}
          </span>
        ) : null}
      </div>

      <h3 className="mt-3 text-base font-bold leading-snug text-slate-900 sm:text-lg">
        {issue.title}
      </h3>

      <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-500">
        {issue.file ? (
          <span className="flex min-w-0 items-center gap-1.5">
            <FileCode2 className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
            <span className="tech truncate font-medium text-slate-700" dir="ltr">
              {issue.file}
              {issue.line ? `:${issue.line}` : ''}
              {issue.end_line && issue.end_line !== issue.line ? `–${issue.end_line}` : ''}
            </span>
          </span>
        ) : null}
        {issue.agent_label ? (
          <span className="flex items-center gap-1.5">
            <UserRound className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
            {issue.agent_label}
          </span>
        ) : null}
        {issue.tool ? (
          <span className="flex items-center gap-1.5">
            <Wrench className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
            <span className="tech" dir="ltr">{issue.tool}</span>
          </span>
        ) : null}
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-3">
        <div className="min-w-0 rounded-xl bg-slate-900 p-3.5 text-slate-100" data-source-block="evidence">
          <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-300">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.evidenceTitle')}
          </p>
          {hasEvidence ? (
            <div className="mt-2 space-y-2">
              {issue.evidence ? (
                <pre className="tech overflow-x-auto whitespace-pre-wrap break-words text-xs leading-relaxed" dir="ltr">
                  {issue.evidence}
                </pre>
              ) : null}
              {issue.base_state || issue.head_state ? (
                <dl className="grid gap-2 text-xs sm:grid-cols-2">
                  {issue.base_state ? (
                    <div>
                      <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">BASE</dt>
                      <dd className="tech mt-0.5 break-all" dir="ltr">{issue.base_state}</dd>
                    </div>
                  ) : null}
                  {issue.head_state ? (
                    <div>
                      <dt className="text-[10px] font-bold uppercase tracking-wide text-slate-400">HEAD</dt>
                      <dd className="tech mt-0.5 break-all" dir="ltr">{issue.head_state}</dd>
                    </div>
                  ) : null}
                </dl>
              ) : null}
            </div>
          ) : (
            <p className="mt-2 text-xs italic leading-relaxed text-slate-300">
              {t('issues.noEvidence')}
            </p>
          )}
        </div>

        <div className="min-w-0 rounded-xl bg-slate-50 p-3.5" data-source-block="interpretation">
          <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-500">
            <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.interpretationTitle')}
          </p>
          {issue.explanation ? (
            <div className="mt-2">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                {t('issues.explanation')}
              </p>
              <p className="mt-1 text-sm leading-relaxed text-slate-700">{issue.explanation}</p>
            </div>
          ) : null}
          {issue.consequence ? (
            <div className="mt-3 rounded-lg bg-amber-50/70 p-2.5">
              <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-amber-800">
                <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                {t('issues.consequence')}
              </p>
              <p className="mt-1 text-sm leading-relaxed text-amber-950">{issue.consequence}</p>
            </div>
          ) : null}
        </div>

        <div className="min-w-0 rounded-xl bg-primary-50/70 p-3.5" data-source-block="recommendation">
          <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-primary-800">
            <Lightbulb className="h-3.5 w-3.5" aria-hidden="true" />
            {t('issues.recommendationTitle')}
          </p>
          {issue.recommendation ? (
            <>
              <p className="mt-2 text-sm leading-relaxed text-primary-950">
                {issue.recommendation}
              </p>
              {issue.recommendation_is_generic ? (
                <p className="mt-2 rounded-lg bg-white/70 px-2.5 py-2 text-xs leading-relaxed text-primary-800">
                  {t('issues.genericRecommendation')}
                </p>
              ) : null}
              {issue.translation_note && !issue.recommendation_is_original ? (
                <p className="mt-1.5 text-[11px] italic text-primary-700/80">
                  {issue.translation_note}
                </p>
              ) : null}
            </>
          ) : (
            <p className="mt-2 text-xs italic leading-relaxed text-primary-800">
              {t('issues.genericRecommendation')}
            </p>
          )}
        </div>
      </div>

      <div className="mt-4">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
          aria-controls={detailsId}
          className="btn-ghost !px-2.5 !py-1.5 text-xs"
        >
          {open ? t('common.hideDetails') : t('common.viewDetails')}
          <ChevronDown
            className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`}
            aria-hidden="true"
          />
        </button>
      </div>

      {open ? (
        <div id={detailsId} className="fade-in mt-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
          <dl className="grid gap-4 md:grid-cols-2">
            <DetailRow label={t('issues.agent')}>
              {issue.agent_label}
              {technical.raw && technical.raw !== technical.key ? (
                <span className="tech ms-1.5 text-xs text-slate-500">({technical.raw})</span>
              ) : null}
            </DetailRow>
            <DetailRow label={t('issues.category')}>{issue.category_label}</DetailRow>
            <DetailRow label={t('issues.file')}>
              {issue.files && issue.files.length > 0 ? (
                <ul className="space-y-1">
                  {issue.files.map((file) => (
                    <li key={file} className="tech break-all text-xs text-slate-700" dir="ltr">
                      {file}
                    </li>
                  ))}
                </ul>
              ) : (
                <span className="tech text-xs" dir="ltr">{issue.file}</span>
              )}
            </DetailRow>
            {issue.line ? (
              <DetailRow label={t('issues.line')}>
                <span className="tech" dir="ltr">
                  {issue.line}
                  {issue.end_line && issue.end_line !== issue.line ? `–${issue.end_line}` : ''}
                </span>
              </DetailRow>
            ) : null}
            {issue.tool ? (
              <DetailRow label={t('issues.analyzer')}>
                <span className="tech" dir="ltr">{issue.tool}</span>
              </DetailRow>
            ) : null}
            {issue.finding_ids && issue.finding_ids.length > 0 ? (
              <DetailRow label={t('issues.findingIds')}>
                <span className="tech" dir="ltr">{issue.finding_ids.join(', ')}</span>
              </DetailRow>
            ) : null}
          </dl>

          {hasOriginalText ? (
            <div className="mt-4 space-y-3 border-t border-slate-200 pt-4">
              {issue.translation_note ? (
                <p className="text-xs italic text-slate-500">{issue.translation_note}</p>
              ) : null}
              {issue.source_description ? (
                <DetailRow label={t('issues.sourceDescription')}>
                  <span className="whitespace-pre-line">{issue.source_description}</span>
                </DetailRow>
              ) : null}
              {issue.source_explanation ? (
                <DetailRow label={t('issues.sourceExplanation')}>
                  <span className="whitespace-pre-line">{issue.source_explanation}</span>
                </DetailRow>
              ) : null}
              {issue.source_impact ? (
                <DetailRow label={t('issues.sourceImpact')}>
                  <span className="whitespace-pre-line">{issue.source_impact}</span>
                </DetailRow>
              ) : null}
            </div>
          ) : null}

          {hasOriginalRecommendation ? (
            <div className="mt-4 border-t border-slate-200 pt-4">
              <DetailRow label={t('issues.originalRecommendation')}>
                <span className="whitespace-pre-line">{issue.recommendation_original}</span>
              </DetailRow>
            </div>
          ) : null}

          {hasEvidence ? (
            <div className="mt-4 space-y-3 border-t border-slate-200 pt-4">
              {issue.evidence ? (
                <DetailRow label={t('issues.evidence')}>
                  <pre className="tech overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-slate-900 p-3 text-xs leading-relaxed text-slate-100" dir="ltr">
                    {issue.evidence}
                  </pre>
                </DetailRow>
              ) : null}
              {issue.base_state || issue.head_state ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  {issue.base_state ? (
                    <DetailRow label="BASE">
                      <code className="tech break-all text-xs" dir="ltr">{issue.base_state}</code>
                    </DetailRow>
                  ) : null}
                  {issue.head_state ? (
                    <DetailRow label="HEAD">
                      <code className="tech break-all text-xs" dir="ltr">{issue.head_state}</code>
                    </DetailRow>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
