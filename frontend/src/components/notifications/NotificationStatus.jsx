import { Mail } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import StatusBadge from '../common/StatusBadge';

export default function NotificationStatus({ notification }) {
  const { t } = useTranslation();
  if (!notification || !notification.requested) {
    return (
      <div className="flex items-center gap-2 text-xs text-slate-500">
        <Mail className="h-3.5 w-3.5" aria-hidden="true" />
        {t('newReview.emailDisabled')}
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 font-semibold text-slate-700">
          <Mail className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
          {t('notification.statusTitle')}
        </span>
        <StatusBadge status={notification.status} label={notification.status_label} />
      </div>
      {notification.email_masked ? (
        <p className="mt-1.5 text-slate-500">
          {t('notification.maskedEmail')} :{' '}
          <span className="tech font-semibold text-slate-700">{notification.email_masked}</span>
        </p>
      ) : null}
      {notification.error ? (
        <p className="mt-1.5 font-medium text-rose-700">{notification.error}</p>
      ) : null}
    </div>
  );
}
