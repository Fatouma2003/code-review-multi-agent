import {
  Boxes,
  Check,
  Circle,
  Code2,
  DownloadCloud,
  FileCheck2,
  FlaskConical,
  Loader2,
  Mail,
  Minus,
  ShieldCheck,
  X,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';

const STAGE_ICONS = {
  fetch_code: DownloadCloud,
  dependency_analysis: Boxes,
  quality_analysis: Code2,
  security_analysis: ShieldCheck,
  final_report: FileCheck2,
  email_notification: Mail,
  dataset_evaluation: FlaskConical,
};

const STAGE_HINTS = {
  fetch_code: 'stages.fetchCodeHint',
  dependency_analysis: 'stages.dependencyHint',
  quality_analysis: 'stages.qualityHint',
  security_analysis: 'stages.securityHint',
  final_report: 'stages.finalHint',
  email_notification: 'stages.emailHint',
  dataset_evaluation: 'stages.datasetHint',
};

const DONE = new Set(['done', 'sent']);
const ACTIVE = new Set(['in_progress', 'running', 'sending']);
const FAILED = new Set(['failed', 'error']);
const SKIPPED = new Set(['skipped', 'unavailable', 'disabled']);

function StepIcon({ status, index }) {
  const base =
    'flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-sm font-bold ring-1 ring-inset';
  if (DONE.has(status)) {
    return (
      <span className={`${base} bg-emerald-50 text-emerald-700 ring-emerald-200`}>
        <Check className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (FAILED.has(status)) {
    return (
      <span className={`${base} bg-rose-50 text-rose-700 ring-rose-200`}>
        <X className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  if (ACTIVE.has(status)) {
    return (
      <span className={`${base} bg-primary-50 text-primary-700 ring-primary-200`}>
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      </span>
    );
  }
  if (status === 'partial') {
    return (
      <span className={`${base} bg-amber-50 text-amber-800 ring-amber-200`}>
        <Circle className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (SKIPPED.has(status)) {
    return (
      <span className={`${base} bg-slate-100 text-slate-500 ring-slate-200`}>
        <Minus className="h-4 w-4" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span className={`${base} bg-white text-slate-500 ring-slate-200`}>
      {index + 1}
    </span>
  );
}

const STATUS_TEXT = {
  done: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  sent: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  failed: 'bg-rose-50 text-rose-700 ring-rose-200',
  error: 'bg-rose-50 text-rose-700 ring-rose-200',
  in_progress: 'bg-primary-50 text-primary-700 ring-primary-200',
  running: 'bg-primary-50 text-primary-700 ring-primary-200',
  sending: 'bg-primary-50 text-primary-700 ring-primary-200',
  partial: 'bg-amber-50 text-amber-800 ring-amber-200',
  skipped: 'bg-slate-100 text-slate-600 ring-slate-200',
  unavailable: 'bg-slate-100 text-slate-600 ring-slate-200',
  disabled: 'bg-slate-100 text-slate-600 ring-slate-200',
  pending: 'bg-slate-100 text-slate-600 ring-slate-200',
};

export default function StageProgress({ stages = [], progress = null }) {
  const { t } = useTranslation();
  const hasProgress = typeof progress === 'number' && progress >= 0 && progress <= 100;

  return (
    <div className="space-y-3">
      {hasProgress ? (
        <div>
          <div className="mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-500">
            <span>{t('newReview.progressTitle')}</span>
            <span className="tabular-nums">{Math.round(progress)}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100" role="presentation">
            <div
              className="h-full rounded-full bg-gradient-to-r from-primary-500 to-blue-500 transition-all duration-500"
              style={{ width: `${Math.max(0, Math.min(100, progress))}%` }}
            />
          </div>
        </div>
      ) : null}

      <ol className="space-y-2.5" aria-label={t('newReview.progressTitle')}>
        {stages.map((stage, index) => {
          const Icon = STAGE_ICONS[stage.key] || Circle;
          const status = stage.status || 'pending';
          const badgeClass = STATUS_TEXT[status] || STATUS_TEXT.pending;
          return (
            <li
              key={stage.key}
              data-stage={stage.key}
              data-stage-status={status}
              className={`flex items-start gap-3 rounded-2xl border px-4 py-3.5 transition ${
                ACTIVE.has(status)
                  ? 'border-primary-200 bg-primary-50/40 shadow-soft'
                  : 'border-slate-200 bg-white'
              }`}
            >
              <StepIcon status={status} index={index} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Icon className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                    <p className="text-sm font-bold text-slate-900">
                      <span className="me-1.5 text-xs font-semibold text-slate-400">
                        {t('stages.stepLabel', { number: index + 1 })}
                      </span>
                      {stage.label}
                    </p>
                  </div>
                  <span
                    className={`chip ring-1 ring-inset ${badgeClass}`}
                  >
                    {stage.status_label || t(`stageStatus.${status}`, { defaultValue: status })}
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">
                  {t(STAGE_HINTS[stage.key] || 'stages.fetchCodeHint')}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
