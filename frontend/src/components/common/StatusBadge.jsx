import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Clock3,
  Loader2,
  MinusCircle,
  XCircle,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';

const STYLES = {
  satisfactory: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  good: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  done: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  sent: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  attention_required: 'bg-amber-50 text-amber-800 ring-amber-200',
  issues: 'bg-amber-50 text-amber-800 ring-amber-200',
  partial: 'bg-amber-50 text-amber-800 ring-amber-200',
  incomplete: 'bg-amber-50 text-amber-800 ring-amber-200',
  in_progress: 'bg-primary-50 text-primary-700 ring-primary-200',
  running: 'bg-primary-50 text-primary-700 ring-primary-200',
  sending: 'bg-primary-50 text-primary-700 ring-primary-200',
  queued: 'bg-primary-50 text-primary-700 ring-primary-200',
  pending: 'bg-slate-100 text-slate-600 ring-slate-200',
  no_analysis: 'bg-slate-100 text-slate-600 ring-slate-200',
  disabled: 'bg-slate-100 text-slate-600 ring-slate-200',
  skipped: 'bg-slate-100 text-slate-600 ring-slate-200',
  unavailable: 'bg-slate-100 text-slate-600 ring-slate-200',
  error: 'bg-rose-50 text-rose-700 ring-rose-200',
  failed: 'bg-rose-50 text-rose-700 ring-rose-200',
};

const ICONS = {
  satisfactory: CheckCircle2,
  good: CheckCircle2,
  done: CheckCircle2,
  sent: CheckCircle2,
  attention_required: AlertTriangle,
  issues: AlertTriangle,
  partial: AlertTriangle,
  incomplete: AlertTriangle,
  in_progress: Loader2,
  running: Loader2,
  sending: Loader2,
  queued: Clock3,
  pending: CircleDashed,
  no_analysis: CircleDashed,
  disabled: MinusCircle,
  skipped: MinusCircle,
  unavailable: MinusCircle,
  error: XCircle,
  failed: XCircle,
};

export default function StatusBadge({ status = 'unknown', label, className = '' }) {
  const { t } = useTranslation();
  const key = STYLES[status] ? status : 'pending';
  const Icon = ICONS[key] || CircleDashed;
  const fallback = t(`status.${key}`, { defaultValue: t(`stageStatus.${key}`) });
  const spinning = ['in_progress', 'running', 'sending'].includes(key);
  return (
    <span
      className={`chip ring-1 ring-inset ${STYLES[key]} ${className}`}
      data-status={key}
    >
      <Icon
        className={`h-3.5 w-3.5 shrink-0 ${spinning ? 'animate-spin' : ''}`}
        aria-hidden="true"
      />
      {label || fallback}
    </span>
  );
}
