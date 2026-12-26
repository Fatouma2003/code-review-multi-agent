import { BellRing, Mail } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function NotificationSection({
  enabled,
  onEnabledChange,
  email,
  onEmailChange,
  error,
  smtpConfigured = true,
  accountEmail = '',
  emailReadOnly = false,
}) {
  const { t } = useTranslation();
  const available = Boolean(smtpConfigured);
  const checked = available && Boolean(enabled);
  const emailValue = emailReadOnly ? accountEmail : email;

  return (
    <section className="card-soft p-4 sm:p-5" aria-labelledby="notification-section-title">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
          <BellRing className="h-5 w-5" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <h2 id="notification-section-title" className="text-base font-bold text-slate-900">
            {t('notification.sectionTitle')}
          </h2>
          <p className="mt-1 text-sm leading-relaxed text-slate-600">
            {t('notification.sectionHelp')}
          </p>
        </div>
      </div>

      <div className="mt-4 space-y-4">
        <label
          className={`flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 transition ${
            available ? 'cursor-pointer hover:border-primary-200' : 'cursor-not-allowed opacity-75'
          }`}
        >
          <input
            type="checkbox"
            checked={checked}
            disabled={!available}
            onChange={(event) => {
              if (available) onEnabledChange(event.target.checked);
            }}
            className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 text-primary-600 accent-primary-600 focus:ring-primary-500 disabled:cursor-not-allowed"
          />
          <span className="min-w-0">
            <span className="block text-sm font-semibold text-slate-800">
              {t('notification.checkboxLabel')}
            </span>
            <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
              {!available
                ? t('notification.unavailableCheckboxHint')
                : checked
                  ? t('notification.enabledHint')
                  : t('notification.disabledHint')}
            </span>
          </span>
        </label>

        <div>
          <label htmlFor="notify-email" className="field-label">
            {t('notification.emailLabel')}
            {!checked ? (
              <span className="ms-1.5 text-xs font-normal text-slate-400">
                ({t('common.optional')})
              </span>
            ) : null}
          </label>
          <div className="relative">
            <Mail
              className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="notify-email"
              type="email"
              inputMode="email"
              autoComplete="email"
              dir="ltr"
              value={emailValue}
              readOnly={emailReadOnly}
              disabled={!available}
              onChange={(event) => {
                if (emailReadOnly || !available) return;
                onEmailChange(event.target.value);
              }}
              placeholder={t('notification.emailPlaceholder')}
              aria-invalid={error ? 'true' : 'false'}
              aria-describedby={error ? 'notify-email-error' : undefined}
              className={`field-input ps-9 ${
                emailReadOnly || !available ? 'bg-slate-50' : ''
              } ${error ? '!border-rose-400 !ring-rose-200' : ''}`}
            />
          </div>
          {error ? (
            <p id="notify-email-error" role="alert" className="mt-1.5 text-xs font-medium text-rose-700">
              {error}
            </p>
          ) : emailReadOnly && accountEmail ? (
            <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
              {t('notification.verifiedAccountHint', { email: accountEmail })}
            </p>
          ) : (
            <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
              {t('notification.sentAfterDone')} {t('notification.languageNote')}
            </p>
          )}
        </div>

        {!available ? (
          <p
            role="status"
            className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-800"
          >
            {t('notification.smtpUnavailable')}
          </p>
        ) : null}
      </div>
    </section>
  );
}
