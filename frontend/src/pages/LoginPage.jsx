import { useEffect, useState } from 'react';
import { AlertCircle, ArrowRight, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getErrorMessage } from '../services/api';
import { isValidEmail } from '../utils/validation';

function safeFrom(state) {
  const from = state?.from;
  if (typeof from !== 'string' || !from.startsWith('/')) return '/';
  if (from.startsWith('/login') || from.startsWith('/register')) return '/';
  return from;
}

export default function LoginPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const { user, loading, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  usePageTitle(t('auth.loginTitle'));

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setError('');
  }, [language]);

  if (user && !loading) {
    return <Navigate to={safeFrom(location.state)} replace />;
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    const trimmed = email.trim();
    if (!trimmed) {
      setError(t('auth.emailRequired'));
      return;
    }
    if (!isValidEmail(trimmed)) {
      setError(t('errors.invalid_email'));
      return;
    }
    if (!password) {
      setError(t('auth.passwordRequired'));
      return;
    }
    setSubmitting(true);
    try {
      await login({ email: trimmed, password, language });
      navigate(safeFrom(location.state), { replace: true });
    } catch (err) {
      setError(getErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <h1 className="text-xl font-extrabold tracking-tight text-slate-900">{t('auth.loginTitle')}</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{t('auth.loginSubtitle')}</p>

      <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>{error}</p>
          </div>
        ) : null}

        <div>
          <label htmlFor="login-email" className="field-label">
            {t('auth.emailLabel')}
          </label>
          <div className="relative">
            <Mail className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="login-email"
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

        <div>
          <label htmlFor="login-password" className="field-label">
            {t('auth.passwordLabel')}
          </label>
          <div className="relative">
            <Lock className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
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

        <div className="flex justify-end">
          <Link to="/forgot-password" className="link text-xs font-semibold">
            {t('auth.forgotLink')}
          </Link>
        </div>

        <button type="submit" disabled={submitting} className="btn-primary w-full disabled:opacity-60">
          {submitting ? t('auth.submittingLogin') : t('auth.submitLogin')}
          <ArrowRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
        </button>
      </form>

      <p className="mt-5 text-center text-sm text-slate-600">
        {t('auth.noAccount')}{' '}
        <Link to="/register" className="link font-semibold">
          {t('auth.createAccount')}
        </Link>
      </p>
    </div>
  );
}
