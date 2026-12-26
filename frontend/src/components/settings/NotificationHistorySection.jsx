import { useCallback, useEffect, useState } from 'react';
import { BellRing, ExternalLink, Mail } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import ErrorBanner from '../common/ErrorBanner';
import { getErrorMessage, listNotifications } from '../../services/api';
import { formatDate } from '../../utils/format';

const STATUS_TONES = {
  sent: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  pending: 'bg-amber-50 text-amber-800 ring-amber-200',
  failed: 'bg-rose-50 text-rose-700 ring-rose-200',
};

export default function NotificationHistorySection({ language }) {
  const { t } = useTranslation();
  const [state, setState] = useState({ loading: true, error: '', items: [], total: 0 });

  const load = useCallback(async () => {
    setState((current) => ({ ...current, loading: true, error: '' }));
    try {
      const payload = await listNotifications(language, { page_size: 10 });
      const items = Array.isArray(payload?.items) ? payload.items : [];
      setState({ loading: false, error: '', items, total: Number(payload?.total || 0) });
    } catch (err) {
      setState((current) => ({
        ...current,
        loading: false,
        error: getErrorMessage(err, t),
      }));
    }
  }, [language, t]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <section className="card p-5 sm:p-6" aria-labelledby="settings-notification-history-title">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
          <BellRing className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h2
            id="settings-notification-history-title"
            className="text-base font-bold text-slate-900"
          >
            {t('settings.historyTitle')}
          </h2>
          <p className="mt-1 text-sm leading-relaxed text-slate-600">
            {t('settings.historyHelp')}
          </p>
        </div>
      </div>

      {state.error ? <ErrorBanner className="mt-4" message={state.error} onRetry={load} /> : null}
      {state.loading && state.items.length === 0 ? (
        <p className="mt-4 text-xs text-slate-500">{t('common.loading')}</p>
      ) : null}
      {!state.loading && !state.error && state.items.length === 0 ? (
        <p className="mt-4 rounded-xl border border-slate-200 bg-slate-50/80 px-3.5 py-3 text-xs text-slate-600">
          {t('settings.historyEmpty')}
        </p>
      ) : null}
      {state.items.length > 0 ? (
        <ul className="mt-4 space-y-2.5">
          {state.items.map((item, index) => (
            <li
              key={`${item.review_id}-${item.date}-${index}`}
              className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Mail className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                  <span className="font-semibold text-slate-800">
                    {item.project_name || item.review_id}
                  </span>
                  <span className="tech text-slate-500" dir="ltr">
                    {item.review_id}
                  </span>
                </div>
                <p className="text-slate-600">
                  {t('settings.historyRecipient')} :{' '}
                  <span className="tech font-semibold text-slate-700" dir="ltr">
                    {item.recipient_email_masked}
                  </span>
                </p>
                <p className="text-slate-500">
                  {t('settings.historyType')} : {item.type_label} ·{' '}
                  {formatDate(item.date, language)}
                </p>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                <span
                  className={`chip ring-1 ring-inset ${
                    STATUS_TONES[item.status] || 'bg-slate-100 text-slate-600 ring-slate-200'
                  }`}
                >
                  {item.status_label}
                </span>
                <Link
                  to={`/reports?review=${encodeURIComponent(item.review_id)}`}
                  className="link inline-flex items-center gap-1 text-xs"
                >
                  {t('settings.historyView')}
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
