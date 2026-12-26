import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  BellRing,
  Check,
  Database,
  ExternalLink,
  FlaskConical,
  Info,
  Languages,
  Mail,
  RefreshCw,
  Save,
  Server,
  ShieldCheck,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import ErrorBanner from '../components/common/ErrorBanner';
import LoadingState from '../components/common/LoadingState';
import PageHeader from '../components/common/PageHeader';
import LanguageSwitcher from '../components/language/LanguageSwitcher';
import NotificationHistorySection from '../components/settings/NotificationHistorySection';
import SmtpSettingsSection from '../components/settings/SmtpSettingsSection';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getConfig, getErrorMessage } from '../services/api';
import { clearPreferences, getPreferences, savePreferences } from '../utils/preferences';
import { isValidEmail } from '../utils/validation';

const LEGACY_URL = import.meta.env.VITE_LEGACY_URL || 'http://127.0.0.1:5000/';

function FeatureRow({ icon: Icon, label, available, availableLabel, unavailableLabel }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm">
      <span className="flex items-center gap-2 font-medium text-slate-700">
        <Icon className="h-4 w-4 text-slate-400" aria-hidden="true" />
        {label}
      </span>
      <span
        className={`chip ring-1 ring-inset ${
          available
            ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
            : 'bg-slate-100 text-slate-600 ring-slate-200'
        }`}
      >
        {available ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : null}
        {available ? availableLabel : unavailableLabel}
      </span>
    </li>
  );
}

export default function SettingsPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const { user, preferences: accountPreferences, updatePreferences } = useAuth();
  const accountMode = Boolean(user);
  usePageTitle(t('settings.title'));

  const initialAccountPrefs = accountPreferences?.notification_preferences || {};
  const initialPrefs = accountMode
    ? {
        email: user?.email || '',
        preferEmail: Boolean(initialAccountPrefs.prefer_email),
      }
    : getPreferences();
  const [email, setEmail] = useState(initialPrefs.email);
  const [preferEmail, setPreferEmail] = useState(initialPrefs.preferEmail);
  const [prefError, setPrefError] = useState('');
  const [prefMessage, setPrefMessage] = useState('');
  const [prefMessageTone, setPrefMessageTone] = useState('success');
  const [savingPrefs, setSavingPrefs] = useState(false);

  useEffect(() => {
    if (!accountMode) return;
    const next = accountPreferences?.notification_preferences || {};
    setEmail(user?.email || '');
    setPreferEmail(Boolean(next.prefer_email));
  }, [accountMode, accountPreferences, user?.email]);

  const [config, setConfig] = useState(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [configError, setConfigError] = useState('');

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

  const handleSave = async (event) => {
    event.preventDefault();
    setPrefError('');
    setPrefMessage('');
    let trimmed = accountMode ? String(user?.email || '').trim() : email.trim();
    if (trimmed && !isValidEmail(trimmed)) {
      setPrefError(t('settings.emailInvalid'));
      return;
    }
    if (preferEmail && !trimmed) {
      setPrefError(t('settings.emailInvalid'));
      return;
    }
    if (accountMode) {
      setSavingPrefs(true);
      try {
        await updatePreferences({
          notification_preferences: { email: trimmed, prefer_email: preferEmail },
        });
        setPrefMessageTone('success');
        setPrefMessage(t('settings.savedAccount'));
      } catch (err) {
        setPrefMessageTone('error');
        setPrefMessage(getErrorMessage(err, t));
      } finally {
        setSavingPrefs(false);
      }
      return;
    }
    const ok = savePreferences({ email: trimmed, preferEmail });
    if (!ok) {
      setPrefMessageTone('error');
      setPrefMessage(t('common.errorGeneric'));
      return;
    }
    setPrefMessageTone('success');
    setPrefMessage(t('settings.saved'));
  };

  const handleReset = async () => {
    setPrefError('');
    setPrefMessage('');
    if (accountMode) {
      setSavingPrefs(true);
      try {
        await updatePreferences({
          notification_preferences: { email: '', prefer_email: false },
        });
        setEmail('');
        setPreferEmail(false);
        setPrefMessageTone('success');
        setPrefMessage(t('settings.resetDone'));
      } catch (err) {
        setPrefMessageTone('error');
        setPrefMessage(getErrorMessage(err, t));
      } finally {
        setSavingPrefs(false);
      }
      return;
    }
    clearPreferences();
    setEmail('');
    setPreferEmail(false);
    setPrefMessageTone('success');
    setPrefMessage(t('settings.resetDone'));
  };

  const features = config?.features || {};
  const backendConnected = Boolean(config) && !configError;

  return (
    <div className="space-y-5">
      <PageHeader title={t('settings.title')} subtitle={t('settings.subtitle')} />

      <section className="card p-5 sm:p-6" aria-labelledby="settings-language-title">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <Languages className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="settings-language-title" className="text-base font-bold text-slate-900">
              {t('settings.languageTitle')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">{t('settings.languageHelp')}</p>
          </div>
        </div>
        <div className="mt-4">
          <LanguageSwitcher variant="cards" />
        </div>
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="settings-notifications-title">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <BellRing className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="settings-notifications-title" className="text-base font-bold text-slate-900">
              {t('settings.notificationsTitle')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">
              {t('settings.notificationsHelp')}
            </p>
          </div>
        </div>

        {config && features.notifications === false ? (
          <p className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-relaxed text-amber-800">
            {t('settings.smtpDisabledNote')}
          </p>
        ) : null}
        {accountMode ? (
          <>
            <p className="mt-4 rounded-xl border border-primary-100 bg-primary-50/70 px-3.5 py-2.5 text-xs leading-relaxed text-primary-900">
              {t('settings.accountSyncedNote')}
            </p>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">
              {t('settings.verifiedAccountNote', { email: user?.email || '' })}
            </p>
          </>
        ) : null}

        <form onSubmit={handleSave} noValidate className="mt-4 space-y-4">
          <div>
            <label htmlFor="settings-email" className="field-label">
              {t('settings.emailLabel')}
            </label>
            <div className="relative max-w-md">
              <Mail
                className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                id="settings-email"
                type="email"
                inputMode="email"
                autoComplete="email"
                dir="ltr"
                value={accountMode ? user?.email || '' : email}
                readOnly={accountMode}
                onChange={(event) => {
                  if (accountMode) return;
                  setEmail(event.target.value);
                  setPrefError('');
                  setPrefMessage('');
                }}
                placeholder={t('settings.emailPlaceholder')}
                aria-invalid={prefError ? 'true' : 'false'}
                aria-describedby={prefError ? 'settings-email-error' : undefined}
                className={`field-input ps-9 ${accountMode ? 'bg-slate-50' : ''} ${
                  prefError ? '!border-rose-400 !ring-rose-200' : ''
                }`}
              />
            </div>
            {prefError ? (
              <p id="settings-email-error" role="alert" className="mt-1.5 text-xs font-medium text-rose-700">
                {prefError}
              </p>
            ) : null}
          </div>

          <label className="flex max-w-xl cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 transition hover:border-primary-200">
            <input
              type="checkbox"
              checked={preferEmail}
              onChange={(event) => {
                setPreferEmail(event.target.checked);
                setPrefMessage('');
              }}
              className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-slate-300 text-primary-600 accent-primary-600 focus:ring-primary-500"
            />
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-slate-800">
                {t('settings.preferEmailTitle')}
              </span>
              <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
                {t('settings.preferEmailHelp')}
              </span>
            </span>
          </label>

          <p className="text-xs leading-relaxed text-slate-500">{t('settings.notifyPrefNote')}</p>

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={savingPrefs} className="btn-primary disabled:opacity-60">
              <Save className="h-4 w-4" aria-hidden="true" />
              {t('settings.save')}
            </button>
            <button type="button" onClick={handleReset} disabled={savingPrefs} className="btn-secondary disabled:opacity-60">
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              {t('settings.reset')}
            </button>
          </div>

          <div aria-live="polite">
            {prefMessage ? (
              <p
                className={`flex items-center gap-1.5 text-xs font-semibold ${
                  prefMessageTone === 'error' ? 'text-rose-700' : 'text-emerald-700'
                }`}
              >
                {prefMessageTone === 'error' ? (
                  <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <Check className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {prefMessage}
              </p>
            ) : null}
          </div>

          <p className="text-xs text-slate-500">
            {(accountMode ? user?.email || '' : email).trim()
              ? t('settings.emailSaved', {
                  email: (accountMode ? user?.email || '' : email).trim(),
                })
              : t('settings.noEmailSaved')}
          </p>
        </form>
      </section>

      {accountMode ? (
        <NotificationHistorySection language={language} />
      ) : null}

      {accountMode && user?.role === 'admin' ? (
        <SmtpSettingsSection language={language} adminEmail={user?.email || ''} />
      ) : null}

      <section className="card p-5 sm:p-6" aria-labelledby="settings-info-title">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <Info className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="settings-info-title" className="text-base font-bold text-slate-900">
              {t('settings.infoTitle')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">
              {t('common.appName')} — {t('common.appTagline')}
            </p>
          </div>
        </div>

        {configLoading && !config ? <LoadingState /> : null}
        {configError ? <ErrorBanner className="mt-4" message={configError} onRetry={loadConfig} /> : null}

        <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
            <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
              {t('settings.version')}
            </dt>
            <dd className="mt-1 text-sm font-bold text-slate-800">1.0.0</dd>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
            <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
              {t('settings.backend')}
            </dt>
            <dd className="mt-1 flex items-center gap-1.5 text-sm font-bold text-slate-800">
              <Server className="h-4 w-4 text-slate-400" aria-hidden="true" />
              <span
                className={`inline-flex h-2 w-2 rounded-full ${backendConnected ? 'bg-emerald-500' : 'bg-rose-500'}`}
                aria-hidden="true"
              />
              {backendConnected ? t('settings.backendOk') : t('settings.backendError')}
            </dd>
          </div>
          {config ? (
            <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
              <dt className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                {t('settings.maxBudget')}
              </dt>
              <dd className="mt-1 text-sm font-bold tabular-nums text-slate-800">
                {config.max_llm_calls_default} / {config.max_llm_calls_limit}
              </dd>
            </div>
          ) : null}
        </dl>

        {config ? (
          <div className="mt-4">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
              {t('settings.features')}
            </h3>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2">
              <FeatureRow
                icon={ShieldCheck}
                label={t('settings.pdfFeature')}
                available={Boolean(features.pdf)}
                availableLabel={t('settings.featureAvailable')}
                unavailableLabel={t('settings.featureUnavailable')}
              />
              <FeatureRow
                icon={BellRing}
                label={t('settings.notificationsFeature')}
                available={Boolean(features.notifications)}
                availableLabel={t('settings.featureAvailable')}
                unavailableLabel={t('settings.featureUnavailable')}
              />
              <FeatureRow
                icon={FlaskConical}
                label={t('settings.benchmarksFeature')}
                available={Boolean(features.benchmarks)}
                availableLabel={t('settings.featureAvailable')}
                unavailableLabel={t('settings.featureUnavailable')}
              />
              <FeatureRow
                icon={Database}
                label={t('settings.datasetPipeline')}
                available={Boolean(config.dataset_pipeline_enabled)}
                availableLabel={t('settings.featureAvailable')}
                unavailableLabel={t('settings.featureUnavailable')}
              />
            </ul>
          </div>
        ) : null}

        <div className="mt-4 flex flex-col gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-3 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-semibold text-slate-700">{t('settings.legacyUi')}</p>
            <p className="mt-0.5 leading-relaxed">{t('settings.legacyUiHelp')}</p>
          </div>
          <a
            href={LEGACY_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="btn-secondary shrink-0 !px-3 !py-2 text-xs"
          >
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            {t('settings.openLegacy')}
          </a>
        </div>
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card-soft p-5" aria-labelledby="settings-data-title">
          <h2 id="settings-data-title" className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <ShieldCheck className="h-4 w-4 text-primary-600" aria-hidden="true" />
            {t('settings.dataTitle')}
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">{t('settings.dataHelp')}</p>
        </section>
        <section className="card-soft p-5" aria-labelledby="settings-limits-title">
          <h2 id="settings-limits-title" className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <Info className="h-4 w-4 text-primary-600" aria-hidden="true" />
            {t('settings.limitsTitle')}
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">{t('settings.limitsText')}</p>
        </section>
      </div>
    </div>
  );
}
