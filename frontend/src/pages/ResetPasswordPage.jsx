import { useEffect, useState } from 'react';
import { AlertCircle, ArrowLeft, CheckCircle2, Eye, EyeOff, Lock } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';
import PasswordChecklist from '../components/auth/PasswordChecklist';
import { changeAppLanguage, SUPPORTED_LANGUAGES } from '../i18n';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getErrorMessage, resetPassword } from '../services/api';
import { isStrongPassword } from '../utils/validation';

export default function ResetPasswordPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  usePageTitle(t('auth.resetTitle'));
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';
  const langParam = searchParams.get('lang');

  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (langParam) {
      const candidate = String(langParam).trim().toLowerCase().slice(0, 2);
      if (SUPPORTED_LANGUAGES.includes(candidate)) changeAppLanguage(candidate);
    }
  }, [langParam]);

  useEffect(() => {
    setError('');
  }, [language]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    if (!token) {
      setError(t('auth.missingToken'));
      return;
    }
    if (!isStrongPassword(password)) {
      setError(t('errors.weak_password'));
      return;
    }
    if (password !== confirmation) {
      setError(t('errors.password_mismatch'));
      return;
    }
    setSubmitting(true);
    try {
      await resetPassword(
        { token, password, password_confirmation: confirmation },
        language,
      );
      setSuccess(true);
      setPassword('');
      setConfirmation('');
    } catch (err) {
      setError(getErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  if (success) {
    return (
      <div>
        <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-800">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-semibold">{t('auth.resetSuccess')}</p>
            <p className="mt-1 text-xs leading-relaxed">{t('auth.resetSuccessHelp')}</p>
          </div>
        </div>
        <Link to="/login" className="btn-primary mt-5 w-full">
          {t('auth.backToLogin')}
        </Link>
      </div>
    );
  }

  return (
    <div>
      <h1 className="text-xl font-extrabold tracking-tight text-slate-900">{t('auth.resetTitle')}</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{t('auth.resetSubtitle')}</p>

      {!token ? (
        <div role="alert" className="mt-5 space-y-4">
          <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>{t('auth.missingToken')}</p>
          </div>
          <Link to="/forgot-password" className="btn-primary w-full">
            {t('auth.requestNewLink')}
          </Link>
          <div className="text-center">
            <Link to="/login" className="link inline-flex items-center gap-1.5 text-sm font-semibold">
              <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
              {t('auth.backToLogin')}
            </Link>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
          {error ? (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>{error}</p>
            </div>
          ) : null}

          <div>
            <label htmlFor="reset-password" className="field-label">
              {t('auth.passwordLabel')}
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input
                id="reset-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                dir="ltr"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={t('auth.passwordPlaceholder')}
                className="field-input ps-9 pe-11"
              />
              <button
                type="button"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? t('auth.hidePassword') : t('auth.showPassword')}
                className="absolute end-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
              >
                {showPassword ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
              </button>
            </div>
          </div>

          <PasswordChecklist password={password} />

          <div>
            <label htmlFor="reset-confirmation" className="field-label">
              {t('auth.passwordConfirmationLabel')}
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input
                id="reset-confirmation"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                dir="ltr"
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
                placeholder={t('auth.passwordConfirmationPlaceholder')}
                className="field-input ps-9"
              />
            </div>
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full disabled:opacity-60">
            {submitting ? t('auth.submittingReset') : t('auth.submitReset')}
          </button>

          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <Link to="/login" className="link inline-flex items-center gap-1.5 font-semibold">
              <ArrowLeft className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
              {t('auth.backToLogin')}
            </Link>
            <Link to="/forgot-password" className="link font-semibold">
              {t('auth.requestNewLink')}
            </Link>
          </div>
        </form>
      )}
    </div>
  );
}
