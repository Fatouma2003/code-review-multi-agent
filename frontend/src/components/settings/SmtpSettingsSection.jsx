import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Check, Info, Mail, RefreshCw, Save, Send, Server, ShieldCheck } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  disableSmtpConfig,
  getErrorMessage,
  getSmtpConfig,
  saveSmtpConfig,
  sendSmtpTestEmail,
  testSmtpConnection,
} from '../../services/api';
import { isValidEmail } from '../../utils/validation';

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

function emptyForm() {
  return {
    host: '',
    port: '587',
    fromAddr: '',
    fromName: 'CodeGuard AI',
    username: '',
    password: '',
    security: 'starttls',
  };
}

function formFromConfig(smtp) {
  return {
    host: smtp?.host || '',
    port: String(smtp?.port || (smtp?.security === 'ssl' ? 465 : 587)),
    fromAddr: smtp?.from_addr || '',
    fromName: smtp?.from_name || 'CodeGuard AI',
    username: smtp?.username || '',
    password: '',
    security: smtp?.security || 'starttls',
  };
}

function formatDate(value, language) {
  if (!value) return '';
  try {
    const locale = language === 'ar' ? 'ar' : language === 'en' ? 'en-GB' : 'fr-FR';
    return new Intl.DateTimeFormat(locale, { dateStyle: 'short', timeStyle: 'short' }).format(
      new Date(value),
    );
  } catch {
    return String(value);
  }
}

export default function SmtpSettingsSection({ language, adminEmail = '' }) {
  const { t } = useTranslation();
  const [config, setConfig] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const [messageTone, setMessageTone] = useState('success');
  const [formError, setFormError] = useState('');

  const applyConfig = useCallback((smtp) => {
    setConfig(smtp);
    setForm(formFromConfig(smtp));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const payload = await getSmtpConfig(language);
      applyConfig(payload?.smtp || null);
    } catch (err) {
      setLoadError(getErrorMessage(err, t));
    } finally {
      setLoading(false);
    }
  }, [applyConfig, language, t]);

  useEffect(() => {
    load();
  }, [load]);

  const updateField = (field, value) => {
    setForm((current) => ({ ...current, [field]: value }));
    setFormError('');
    setMessage('');
  };

  const validate = () => {
    const host = form.host.trim();
    const fromAddr = form.fromAddr.trim();
    const port = Number(form.port);
    if (!host) return t('settings.smtp.invalidHost');
    if (!Number.isInteger(port) || port < 1 || port > 65535) return t('settings.smtp.invalidPort');
    if (!isValidEmail(fromAddr)) return t('settings.smtp.invalidFrom');
    if (form.security === 'none' && !LOCAL_HOSTS.has(host.toLowerCase())) {
      return t('errors.smtp_insecure_not_allowed');
    }
    return '';
  };

  const showError = (err) => {
    setMessageTone('error');
    setMessage(getErrorMessage(err, t));
  };

  const handleSave = async (event) => {
    event.preventDefault();
    setFormError('');
    setMessage('');
    const error = validate();
    if (error) {
      setFormError(error);
      return;
    }
    setBusy('save');
    try {
      const payload = {
        host: form.host.trim(),
        port: Number(form.port),
        from_addr: form.fromAddr.trim(),
        from_name: form.fromName.trim() || 'CodeGuard AI',
        username: form.username.trim(),
        security: form.security,
        enabled: true,
      };
      if (form.password) payload.password = form.password;
      const response = await saveSmtpConfig(payload, language);
      applyConfig(response?.smtp || null);
      setMessageTone('success');
      setMessage(t('settings.smtp.saved'));
    } catch (err) {
      showError(err);
    } finally {
      setBusy('');
    }
  };

  const handleTestConnection = async () => {
    setMessage('');
    setFormError('');
    if (!config?.configured) {
      setMessageTone('error');
      setMessage(t('settings.smtp.notConfiguredTest'));
      return;
    }
    setBusy('test');
    try {
      const response = await testSmtpConnection(language);
      setConfig(response?.smtp || config);
      setMessageTone('success');
      setMessage(t('settings.smtp.connectionOk'));
    } catch (err) {
      showError(err);
      try {
        const refreshed = await getSmtpConfig(language);
        if (refreshed?.smtp) setConfig(refreshed.smtp);
      } catch {
        // L'erreur de test reste affichée même si le statut ne peut être rechargé.
      }
    } finally {
      setBusy('');
    }
  };

  const handleSendTest = async () => {
    setMessage('');
    setFormError('');
    if (!config?.configured) {
      setMessageTone('error');
      setMessage(t('settings.smtp.notConfiguredTest'));
      return;
    }
    setBusy('email');
    try {
      const response = await sendSmtpTestEmail(adminEmail, language);
      setConfig(response?.smtp || config);
      setMessageTone('success');
      setMessage(t('settings.smtp.testEmailSent', { email: adminEmail || config.from_addr || '' }));
    } catch (err) {
      showError(err);
      try {
        const refreshed = await getSmtpConfig(language);
        if (refreshed?.smtp) setConfig(refreshed.smtp);
      } catch {
        // L'erreur d'envoi reste affichée même si le statut ne peut être rechargé.
      }
    } finally {
      setBusy('');
    }
  };

  const handleDisable = async () => {
    setMessage('');
    setFormError('');
    setBusy('disable');
    try {
      const response = await disableSmtpConfig(language);
      applyConfig(response?.smtp || null);
      setMessageTone('success');
      setMessage(t('settings.smtp.disabledOk'));
    } catch (err) {
      showError(err);
    } finally {
      setBusy('');
    }
  };

  const available = Boolean(config?.configured);
  const checkStatus = config?.last_check_ok;
  const checkErrorCode = config?.last_check_error;
  const checkErrorText = checkErrorCode
    ? t(`errors.${checkErrorCode}`, { defaultValue: checkErrorCode })
    : '';
  const localInsecure = form.security === 'none' && LOCAL_HOSTS.has(form.host.trim().toLowerCase());

  return (
    <section className="card p-5 sm:p-6" aria-labelledby="settings-smtp-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <Server className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="settings-smtp-title" className="text-base font-bold text-slate-900">
              {t('settings.smtp.title')}
            </h2>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-slate-600">
              {t('settings.smtp.help')}
            </p>
          </div>
        </div>
        {config ? (
          <span
            className={`chip ring-1 ring-inset ${
              available
                ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                : 'bg-amber-50 text-amber-800 ring-amber-200'
            }`}
          >
            {available ? (
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {available ? t('settings.smtp.available') : t('settings.smtp.unavailable')}
          </span>
        ) : null}
      </div>

      {loading && !config ? (
        <p className="mt-4 text-xs text-slate-500">{t('common.loading')}</p>
      ) : null}
      {loadError ? (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
          <span>{loadError}</span>
          <button type="button" onClick={load} className="btn-secondary !px-2.5 !py-1.5 text-xs">
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      {config ? (
        <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
            <dt className="font-bold uppercase tracking-wide text-slate-400">
              {t('settings.smtp.source')}
            </dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {config.source === 'admin'
                ? t('settings.smtp.sourceAdmin')
                : config.source === 'environment'
                  ? t('settings.smtp.sourceEnvironment')
                  : t('settings.smtp.sourceNone')}
            </dd>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
            <dt className="font-bold uppercase tracking-wide text-slate-400">
              {t('settings.smtp.lastCheck')}
            </dt>
            <dd className="mt-1 font-semibold text-slate-800" dir="ltr">
              {config.last_check_at
                ? formatDate(config.last_check_at, language)
                : t('settings.smtp.neverChecked')}
            </dd>
            {config.last_check_at ? (
              <dd
                className={`mt-1 font-medium ${
                  checkStatus === true
                    ? 'text-emerald-700'
                    : checkStatus === false
                      ? 'text-rose-700'
                      : 'text-slate-500'
                }`}
              >
                {checkStatus === true
                  ? t('settings.smtp.lastCheckOk')
                  : checkStatus === false
                    ? t('settings.smtp.lastCheckFailed')
                    : ''}
                {checkStatus === false && checkErrorText ? ` — ${checkErrorText}` : ''}
              </dd>
            ) : null}
          </div>
          <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-3">
            <dt className="font-bold uppercase tracking-wide text-slate-400">
              {t('settings.smtp.password')}
            </dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {config.password_configured
                ? t('settings.smtp.passwordConfiguredShort')
                : t('settings.smtp.passwordNotConfigured')}
            </dd>
          </div>
        </dl>
      ) : null}

      <form onSubmit={handleSave} noValidate className="mt-5 space-y-4">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label htmlFor="smtp-host" className="field-label">
              {t('settings.smtp.host')}
            </label>
            <input
              id="smtp-host"
              type="text"
              dir="ltr"
              autoComplete="off"
              value={form.host}
              onChange={(event) => updateField('host', event.target.value)}
              placeholder={t('settings.smtp.hostPlaceholder')}
              className="field-input"
            />
          </div>
          <div>
            <label htmlFor="smtp-port" className="field-label">
              {t('settings.smtp.port')}
            </label>
            <input
              id="smtp-port"
              type="number"
              min="1"
              max="65535"
              dir="ltr"
              value={form.port}
              onChange={(event) => updateField('port', event.target.value)}
              className="field-input max-w-40"
            />
          </div>
          <div>
            <label htmlFor="smtp-from-addr" className="field-label">
              {t('settings.smtp.fromAddr')}
            </label>
            <input
              id="smtp-from-addr"
              type="email"
              dir="ltr"
              autoComplete="off"
              value={form.fromAddr}
              onChange={(event) => updateField('fromAddr', event.target.value)}
              placeholder={t('settings.smtp.fromAddrPlaceholder')}
              className="field-input"
            />
          </div>
          <div>
            <label htmlFor="smtp-from-name" className="field-label">
              {t('settings.smtp.fromName')}
            </label>
            <input
              id="smtp-from-name"
              type="text"
              value={form.fromName}
              onChange={(event) => updateField('fromName', event.target.value)}
              placeholder="CodeGuard AI"
              className="field-input"
            />
          </div>
          <div>
            <label htmlFor="smtp-username" className="field-label">
              {t('settings.smtp.username')}
            </label>
            <input
              id="smtp-username"
              type="text"
              dir="ltr"
              autoComplete="off"
              value={form.username}
              onChange={(event) => updateField('username', event.target.value)}
              placeholder={t('settings.smtp.usernamePlaceholder')}
              className="field-input"
            />
          </div>
          <div>
            <label htmlFor="smtp-password" className="field-label">
              {t('settings.smtp.password')}
            </label>
            <input
              id="smtp-password"
              type="password"
              dir="ltr"
              autoComplete="new-password"
              value={form.password}
              onChange={(event) => updateField('password', event.target.value)}
              placeholder={
                config?.password_configured
                  ? t('settings.smtp.passwordKeepPlaceholder')
                  : t('settings.smtp.passwordPlaceholder')
              }
              className="field-input"
            />
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              {config?.password_configured
                ? t('settings.smtp.passwordKeep')
                : t('settings.smtp.secretNote')}
            </p>
          </div>
          <div className="md:col-span-2">
            <label htmlFor="smtp-security" className="field-label">
              {t('settings.smtp.security')}
            </label>
            <select
              id="smtp-security"
              value={form.security}
              onChange={(event) => updateField('security', event.target.value)}
              className="field-input max-w-md"
            >
              <option value="starttls">{t('settings.smtp.securityStarttls')}</option>
              <option value="ssl">{t('settings.smtp.securitySsl')}</option>
              <option value="none">{t('settings.smtp.securityNone')}</option>
            </select>
            {form.security === 'none' ? (
              <p
                role="alert"
                className={`mt-1.5 text-xs leading-relaxed ${
                  localInsecure ? 'text-amber-800' : 'font-medium text-rose-700'
                }`}
              >
                {t('settings.smtp.insecureLocalWarning')}
              </p>
            ) : null}
          </div>
        </div>

        <p className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50/80 px-3.5 py-2.5 text-xs leading-relaxed text-slate-600">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary-600" aria-hidden="true" />
          <span>
            {t('settings.smtp.secretNote')} {t('settings.smtp.gmailHint')}
          </span>
        </p>

        {formError ? (
          <p role="alert" className="text-xs font-medium text-rose-700">
            {formError}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-2.5">
          <button type="submit" disabled={Boolean(busy)} className="btn-primary disabled:opacity-60">
            <Save className="h-4 w-4" aria-hidden="true" />
            {busy === 'save' ? t('settings.smtp.saving') : t('settings.smtp.save')}
          </button>
          <button
            type="button"
            onClick={handleTestConnection}
            disabled={Boolean(busy)}
            className="btn-secondary disabled:opacity-60"
          >
            <Server className="h-4 w-4" aria-hidden="true" />
            {busy === 'test' ? t('settings.smtp.testingConnection') : t('settings.smtp.testConnection')}
          </button>
          <button
            type="button"
            onClick={handleSendTest}
            disabled={Boolean(busy)}
            className="btn-secondary disabled:opacity-60"
          >
            <Send className="h-4 w-4" aria-hidden="true" />
            {busy === 'email' ? t('settings.smtp.sendingTest') : t('settings.smtp.sendTest')}
          </button>
          <button
            type="button"
            onClick={handleDisable}
            disabled={Boolean(busy)}
            className="btn-secondary disabled:opacity-60"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {busy === 'disable' ? t('settings.smtp.disabling') : t('settings.smtp.disable')}
          </button>
        </div>
        <p className="flex items-start gap-1.5 text-xs leading-relaxed text-slate-500">
          <Mail className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>
            {t('settings.smtp.testEmailHint')} {t('settings.smtp.testNeedsSaved')}
          </span>
        </p>
        <div aria-live="polite">
          {message ? (
            <p
              className={`flex items-start gap-1.5 text-xs font-semibold ${
                messageTone === 'error' ? 'text-rose-700' : 'text-emerald-700'
              }`}
            >
              {messageTone === 'error' ? (
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <Check className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              <span>{message}</span>
            </p>
          ) : null}
        </div>
        <p className="flex items-start gap-1.5 text-xs leading-relaxed text-slate-500">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{t('settings.smtp.sharedNote')}</span>
        </p>
      </form>
    </section>
  );
}
