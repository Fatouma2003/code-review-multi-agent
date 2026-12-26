import { AlertCircle, AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';

const STYLES = {
  critical: 'bg-rose-50 text-rose-700 ring-rose-200',
  important: 'bg-amber-50 text-amber-800 ring-amber-200',
  remark: 'bg-sky-50 text-sky-700 ring-sky-200',
  unknown: 'bg-slate-100 text-slate-700 ring-slate-200',
  unclassified: 'bg-slate-100 text-slate-700 ring-slate-200',
  good: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
};

const ICONS = {
  critical: ShieldAlert,
  important: AlertTriangle,
  remark: Info,
  unknown: AlertCircle,
  unclassified: AlertCircle,
  good: CheckCircle2,
};

export default function SeverityBadge({ severity = 'unknown', className = '' }) {
  const { t } = useTranslation();
  const key = ['critical', 'important', 'remark', 'good'].includes(severity)
    ? severity
    : 'unknown';
  const Icon = ICONS[key] || AlertCircle;
  return (
    <span
      className={`chip ring-1 ring-inset ${STYLES[key]} ${className}`}
      data-severity={key}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {t(`severity.${key}`)}
    </span>
  );
}
