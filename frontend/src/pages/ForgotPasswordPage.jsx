import { useEffect, useState } from 'react';
import { AlertCircle, ArrowLeft, CheckCircle2, Mail } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { forgotPassword, getErrorMessage } from '../services/api';
import { isValidEmail } from '../utils/validation';

export default function ForgotPasswordPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  usePageTitle(t('auth.forgotTitle'));

  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setError('');
    setResult(null);
  }, [language]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    setResult(null);
    const trimmed = email.trim();
    if (!trimmed) {
      setError(t('auth.emailRequired'));
      return;
    }
    if (!isValidEmail(trimmed)) {
      setError(t('errors.invalid_email'));
      return;
    }
    setSubmitting(true);
    try {
      const payload = await forgotPassword(trimmed, language);
      setResult(payload);
    } catch (err) {
      setError(getErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <h1 className="text-xl font-extrabold tracking-tight text-slate-900">{t('auth.forgotTitle')}</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{t('auth.forgotSubtitle')}</p>

      <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>{error}</p>
          </div>
        ) : null}

        {result ? (
          <div
            role="status"
            className={`flex items-start gap-2 rounded-xl border px-3.5 py-3 text-sm ${
              result.delivery_configured
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                : 'border-amber-200 bg-amber-50 text-amber-900'
            }`}
          >
            {result.delivery_configured ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            ) : (
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            <div className="space-y-1">
              <p>{result.message}</p>
              {result.delivery_configured ? (
                <p className="text-xs leading-relaxed">{t('auth.forgotEmailHelp')}</p>
              ) : (
                <p className="text-xs leading-relaxed">{t('auth.forgotNotConfiguredNote')}</p>
              )}
            </div>
          </div>
        ) : null}

        <div>
          <label htmlFor="forgot-email" className="field-label">
            {t('auth.emailLabel')}
          </label>
          <div className="relative">
            <Mail className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="forgot-email"
              type="email"
              inputMode="email"
              autoComplete="email"
              dir="ltr"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder={t('auth.emailPlaceholder')}
              className="field-input ps-9"
            />
          </div>
        </div>

        <button type="submit" disabled={submitting} className="btn-primary w-full disabled:opacity-60">
          {submitting ? t('auth.submittingForgot') : t('auth.submitForgot')}
        </button>
      </form>

      <div className="mt-5 text-center">
        <Link to="/login" className="link inline-flex items-center gap-1.5 text-sm font-semibold">
          <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
          {t('auth.backToLogin')}
        </Link>
      </div>
    </div>
  );
}
