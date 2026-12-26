import { AlertTriangle, Info, ShieldAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function CountsStrip({ summary = {} }) {
  const { t } = useTranslation();
  const items = [
    {
      key: 'critical',
      label: t('severity.critical'),
      value: summary.critical || 0,
      icon: ShieldAlert,
      classes: 'border-rose-200 bg-rose-50 text-rose-700',
      iconClasses: 'bg-rose-100 text-rose-700',
    },
    {
      key: 'important',
      label: t('severity.important'),
      value: summary.important || 0,
      icon: AlertTriangle,
      classes: 'border-amber-200 bg-amber-50 text-amber-800',
      iconClasses: 'bg-amber-100 text-amber-800',
    },
    {
      key: 'remarks',
      label: t('severity.remark'),
      value: summary.remarks || 0,
      icon: Info,
      classes: 'border-sky-200 bg-sky-50 text-sky-700',
      iconClasses: 'bg-sky-100 text-sky-700',
    },
  ];

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.key}
              className={`flex items-center justify-between gap-3 rounded-2xl border px-4 py-3.5 ${item.classes}`}
            >
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide opacity-80">
                  {item.label}
                </p>
                <p className="mt-0.5 text-2xl font-extrabold tabular-nums">{item.value}</p>
              </div>
              <div className={`flex h-10 w-10 items-center justify-center rounded-xl ${item.iconClasses}`}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </div>
          );
        })}
      </div>
      {summary.unclassified > 0 || summary.unknown_scope > 0 ? (
        <p className="text-xs leading-relaxed text-slate-500">
          {t('issues.unknownSeverityNote')}
        </p>
      ) : null}
    </div>
  );
}
