import { useEffect, useState } from 'react';
import { AlertCircle, ArrowRight, Eye, EyeOff, Lock, Mail, UserRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import PasswordChecklist from '../components/auth/PasswordChecklist';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getErrorMessage } from '../services/api';
import { isStrongPassword, isValidEmail, isValidName } from '../utils/validation';

export default function RegisterPage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const { user, loading, register } = useAuth();
  const navigate = useNavigate();
  usePageTitle(t('auth.registerTitle'));

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setError('');
  }, [language]);

  if (user && !loading) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    if (!isValidName(trimmedName)) {
      setError(t('errors.invalid_name'));
      return;
    }
    if (!trimmedEmail) {
      setError(t('auth.emailRequired'));
      return;
    }
    if (!isValidEmail(trimmedEmail)) {
      setError(t('errors.invalid_email'));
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
      await register({
        name: trimmedName,
        email: trimmedEmail,
        password,
        password_confirmation: confirmation,
        language,
      });
      navigate('/', { replace: true });
    } catch (err) {
      setError(getErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <h1 className="text-xl font-extrabold tracking-tight text-slate-900">{t('auth.registerTitle')}</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{t('auth.registerSubtitle')}</p>

      <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>{error}</p>
          </div>
        ) : null}

        <div>
          <label htmlFor="register-name" className="field-label">
            {t('auth.nameLabel')}
          </label>
          <div className="relative">
            <UserRound className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="register-name"
              type="text"
              autoComplete="name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder={t('auth.namePlaceholder')}
              className="field-input ps-9"
            />
          </div>
        </div>

        <div>
          <label htmlFor="register-email" className="field-label">
            {t('auth.emailLabel')}
          </label>
          <div className="relative">
            <Mail className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="register-email"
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
          <label htmlFor="register-password" className="field-label">
            {t('auth.passwordLabel')}
          </label>
          <div className="relative">
            <Lock className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="register-password"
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
          <label htmlFor="register-confirmation" className="field-label">
            {t('auth.passwordConfirmationLabel')}
          </label>
          <div className="relative">
            <Lock className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              id="register-confirmation"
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
          {submitting ? t('auth.submittingRegister') : t('auth.submitRegister')}
          <ArrowRight className="h-4 w-4 rtl:rotate-180" aria-hidden="true" />
        </button>
      </form>

      <p className="mt-5 text-center text-sm text-slate-600">
        {t('auth.haveAccount')}{' '}
        <Link to="/login" className="link font-semibold">
          {t('auth.signIn')}
        </Link>
      </p>
    </div>
  );
}
