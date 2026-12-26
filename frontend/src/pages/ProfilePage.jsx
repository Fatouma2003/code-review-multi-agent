import { useEffect, useState } from 'react';
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  KeyRound,
  LogOut,
  Mail,
  Save,
  ShieldCheck,
  UserRound,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../components/common/PageHeader';
import PasswordChecklist from '../components/auth/PasswordChecklist';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../hooks/useLanguage';
import { usePageTitle } from '../hooks/usePageTitle';
import { getErrorMessage } from '../services/api';
import { formatDate } from '../utils/format';
import { isStrongPassword, isValidEmail, isValidName } from '../utils/validation';

export default function ProfilePage() {
  const { t } = useTranslation();
  const { language } = useLanguage();
  const { user, updateProfile, logout } = useAuth();
  const navigate = useNavigate();
  usePageTitle(t('profile.title'));

  const [name, setName] = useState(user?.name || '');
  const [email, setEmail] = useState(user?.email || '');
  const [profileError, setProfileError] = useState('');
  const [profileMessage, setProfileMessage] = useState('');
  const [savingProfile, setSavingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [passwordError, setPasswordError] = useState('');
  const [passwordMessage, setPasswordMessage] = useState('');
  const [savingPassword, setSavingPassword] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    if (user) {
      setName(user.name || '');
      setEmail(user.email || '');
    }
  }, [user]);

  useEffect(() => {
    setProfileError('');
    setPasswordError('');
  }, [language]);

  if (!user) {
    return <p className="text-sm text-slate-600">{t('profile.noUser')}</p>;
  }

  const handleProfileSubmit = async (event) => {
    event.preventDefault();
    setProfileError('');
    setProfileMessage('');
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    if (!isValidName(trimmedName)) {
      setProfileError(t('errors.invalid_name'));
      return;
    }
    if (!isValidEmail(trimmedEmail)) {
      setProfileError(t('errors.invalid_email'));
      return;
    }
    setSavingProfile(true);
    try {
      await updateProfile({ name: trimmedName, email: trimmedEmail });
      setProfileMessage(t('profile.profileSaved'));
    } catch (err) {
      setProfileError(getErrorMessage(err, t));
    } finally {
      setSavingProfile(false);
    }
  };

  const handlePasswordSubmit = async (event) => {
    event.preventDefault();
    setPasswordError('');
    setPasswordMessage('');
    if (!currentPassword) {
      setPasswordError(t('profile.currentPasswordRequired'));
      return;
    }
    if (!isStrongPassword(newPassword)) {
      setPasswordError(t('errors.weak_password'));
      return;
    }
    if (newPassword !== confirmation) {
      setPasswordError(t('errors.password_mismatch'));
      return;
    }
    setSavingPassword(true);
    try {
      await updateProfile({
        current_password: currentPassword,
        new_password: newPassword,
        password_confirmation: confirmation,
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmation('');
      setPasswordMessage(t('profile.passwordSaved'));
    } catch (err) {
      setPasswordError(getErrorMessage(err, t));
    } finally {
      setSavingPassword(false);
    }
  };

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await logout();
    } catch (err) {
      setProfileError(getErrorMessage(err, t));
    } finally {
      setLoggingOut(false);
      navigate('/login', { replace: true });
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader title={t('profile.title')} subtitle={t('profile.subtitle')} />

      <section className="card p-5 sm:p-6" aria-labelledby="profile-account-title">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <UserRound className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="profile-account-title" className="text-base font-bold text-slate-900">
              {t('profile.accountTitle')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">{t('profile.accountHelp')}</p>
          </div>
        </div>

        <dl className="mt-4 flex flex-wrap gap-2">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
            <ShieldCheck className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            {t('profile.roleLabel')} : {user.role === 'admin' ? t('profile.roleAdmin') : t('profile.roleUser')}
          </div>
          {user.created_at ? (
            <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
              <CalendarDays className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
              {t('profile.memberSince')} {formatDate(user.created_at, language)}
            </div>
          ) : null}
        </dl>

        <form onSubmit={handleProfileSubmit} noValidate className="mt-5 space-y-4">
          {profileError ? (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>{profileError}</p>
            </div>
          ) : null}
          {profileMessage ? (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-800">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>{profileMessage}</p>
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="profile-name" className="field-label">
                {t('profile.nameLabel')}
              </label>
              <div className="relative">
                <UserRound className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                <input
                  id="profile-name"
                  type="text"
                  autoComplete="name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  className="field-input ps-9"
                />
              </div>
            </div>
            <div>
              <label htmlFor="profile-email" className="field-label">
                {t('profile.emailLabel')}
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                <input
                  id="profile-email"
                  type="email"
                  inputMode="email"
                  autoComplete="email"
                  dir="ltr"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="field-input ps-9"
                />
              </div>
            </div>
          </div>

          <button type="submit" disabled={savingProfile} className="btn-primary disabled:opacity-60">
            <Save className="h-4 w-4" aria-hidden="true" />
            {savingProfile ? t('profile.savingProfile') : t('profile.saveProfile')}
          </button>
        </form>
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="profile-password-title">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600">
            <KeyRound className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 id="profile-password-title" className="text-base font-bold text-slate-900">
              {t('profile.passwordTitle')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">{t('profile.passwordHelp')}</p>
          </div>
        </div>

        <form onSubmit={handlePasswordSubmit} noValidate className="mt-5 space-y-4">
          {passwordError ? (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>{passwordError}</p>
            </div>
          ) : null}
          {passwordMessage ? (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-800">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>{passwordMessage}</p>
            </div>
          ) : null}

          <div>
            <label htmlFor="profile-current-password" className="field-label">
              {t('profile.currentPasswordLabel')}
            </label>
            <input
              id="profile-current-password"
              type="password"
              autoComplete="current-password"
              dir="ltr"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              className="field-input"
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="profile-new-password" className="field-label">
                {t('profile.newPasswordLabel')}
              </label>
              <input
                id="profile-new-password"
                type="password"
                autoComplete="new-password"
                dir="ltr"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                className="field-input"
              />
            </div>
            <div>
              <label htmlFor="profile-confirm-password" className="field-label">
                {t('profile.confirmPasswordLabel')}
              </label>
              <input
                id="profile-confirm-password"
                type="password"
                autoComplete="new-password"
                dir="ltr"
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
                className="field-input"
              />
            </div>
          </div>
          <PasswordChecklist password={newPassword} />
          <button type="submit" disabled={savingPassword} className="btn-primary disabled:opacity-60">
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            {savingPassword ? t('profile.changingPassword') : t('profile.changePassword')}
          </button>
        </form>
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="profile-security-title">
        <h2 id="profile-security-title" className="flex items-center gap-2 text-base font-bold text-slate-900">
          <ShieldCheck className="h-5 w-5 text-primary-600" aria-hidden="true" />
          {t('profile.securityTitle')}
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-600">{t('profile.securityHelp')}</p>
        <div className="mt-4 flex flex-col gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-3 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-semibold text-slate-700">{t('profile.logoutTitle')}</p>
            <p className="mt-0.5">{t('profile.logoutHelp')}</p>
          </div>
          <button type="button" onClick={handleLogout} disabled={loggingOut} className="btn-secondary shrink-0 !px-3 !py-2 text-xs disabled:opacity-60">
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            {loggingOut ? t('auth.loggingOut') : t('profile.logoutButton')}
          </button>
        </div>
      </section>
    </div>
  );
}
