import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ProtectedRoute from '../components/auth/ProtectedRoute';
import Header from '../components/layout/Header';
import { AuthProvider } from '../context/AuthContext';
import i18n from '../i18n';
import ar from '../i18n/locales/ar.json';
import fr from '../i18n/locales/fr.json';
import ForgotPasswordPage from '../pages/ForgotPasswordPage';
import LoginPage from '../pages/LoginPage';
import ProfilePage from '../pages/ProfilePage';
import RegisterPage from '../pages/RegisterPage';
import ResetPasswordPage from '../pages/ResetPasswordPage';
import SettingsPage from '../pages/SettingsPage';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getMe: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    forgotPassword: vi.fn(),
    resetPassword: vi.fn(),
    updateProfile: vi.fn(),
    updatePreferences: vi.fn(),
    getConfig: vi.fn(),
    listNotifications: vi.fn(),
  };
});

import * as api from '../services/api';

const PASSWORD = 'StrongPass!1234';
const NEW_PASSWORD = 'NewStrongPass!5678';
const USER = {
  id: 1,
  name: 'Alice Martin',
  email: 'alice@example.com',
  role: 'user',
  created_at: '2026-12-20T10:00:00+00:00',
  updated_at: '2026-12-20T10:00:00+00:00',
  is_active: true,
};
const PREFS = {
  language: 'fr',
  notification_preferences: { email: 'alice@example.com', prefer_email: false },
  created_at: '2026-12-20T10:00:00+00:00',
  updated_at: '2026-12-20T10:00:00+00:00',
};
const CONFIG = {
  app_name: 'CodeGuard AI',
  language: 'fr',
  supported_languages: ['fr', 'en', 'ar'],
  default_language: 'fr',
  max_llm_calls_default: 20,
  max_llm_calls_limit: 100,
  dataset_pipeline_enabled: false,
  features: { pdf: true, notifications: false, benchmarks: true, auth: true },
  password_requirements: { min_length: 12, max_length: 128 },
  notes: {},
};

function authPayload({ user = {}, preferences = {}, csrf_token = 'csrf-memory' } = {}) {
  return {
    authenticated: true,
    user: { ...USER, ...user },
    preferences: {
      ...PREFS,
      ...preferences,
      notification_preferences: {
        ...PREFS.notification_preferences,
        ...(preferences.notification_preferences || {}),
      },
    },
    csrf_token,
    session_expires_at: '2026-12-26T10:00:00+00:00',
  };
}

function resetApiMocks() {
  for (const name of [
    'getMe',
    'login',
    'register',
    'logout',
    'forgotPassword',
    'resetPassword',
    'updateProfile',
    'updatePreferences',
    'getConfig',
    'listNotifications',
  ]) {
    api[name].mockReset();
  }
  api.getMe.mockRejectedValue(Object.assign(new Error('auth required'), { code: 'auth_required' }));
  api.getConfig.mockResolvedValue(CONFIG);
  api.listNotifications.mockResolvedValue({ items: [], total: 0 });
  api.logout.mockResolvedValue({ logged_out: true });
}

async function renderRoutes(initialEntries, routes) {
  let result;
  await act(async () => {
    result = render(
      <AuthProvider>
        <MemoryRouter
          initialEntries={initialEntries}
          future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
        >
          <Routes>{routes}</Routes>
        </MemoryRouter>
      </AuthProvider>,
    );
  });
  return result;
}

function noAuthInStorage() {
  const dump = JSON.stringify(window.localStorage);
  expect(dump).not.toContain('csrf-memory');
  expect(dump).not.toContain('codeguard_session');
  expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();
}

beforeEach(() => {
  vi.clearAllMocks();
  resetApiMocks();
});

describe('LoginPage', () => {
  it('valide, affiche l’erreur générique puis redirige vers la page demandée', async () => {
    api.login.mockRejectedValueOnce(
      Object.assign(new Error('unauthorized'), { code: 'invalid_credentials', backendMessage: '' }),
    );
    await renderRoutes([{ pathname: '/login', state: { from: '/history' } }], [
      <Route key="login" path="/login" element={<LoginPage />} />,
      <Route key="history" path="/history" element={<div>historique privé</div>} />,
    ]);

    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitLogin }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.auth.emailRequired);

    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'bad-email' } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitLogin }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_email);

    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'alice@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitLogin }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_credentials);
    expect(api.login).toHaveBeenLastCalledWith('alice@example.com', PASSWORD, 'fr');

    api.login.mockResolvedValueOnce(authPayload());
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitLogin }));
    expect(await screen.findByText('historique privé')).toBeInTheDocument();
    expect(api.login).toHaveBeenCalledTimes(2);
    expect(api.getCsrfToken()).toBe('csrf-memory');
    noAuthInStorage();
  });

  it('affiche l’erreur de limitation de tentatives', async () => {
    api.login.mockRejectedValueOnce(
      Object.assign(new Error('too many'), { code: 'rate_limited', backendMessage: '' }),
    );
    await renderRoutes(['/login'], [<Route key="login" path="/login" element={<LoginPage />} />]);
    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'alice@example.com' } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitLogin }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.rate_limited);
  });
});

describe('RegisterPage', () => {
  it('valide le nom, l’email, la robustesse et la confirmation avant l’appel serveur', async () => {
    api.register.mockResolvedValueOnce(authPayload());
    await renderRoutes(['/register'], [
      <Route key="register" path="/register" element={<RegisterPage />} />,
      <Route key="home" path="/" element={<div>accueil privé</div>} />,
    ]);

    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_name);

    fireEvent.change(screen.getByLabelText(fr.auth.nameLabel), { target: { value: 'Alice Martin' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.auth.emailRequired);

    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'not-an-email' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_email);

    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'alice@example.com' } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: 'weak' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.weak_password);
    expect(screen.getByText(fr.auth.reqLength).closest('li')).toHaveAttribute('data-satisfied', 'false');

    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: PASSWORD } });
    expect(screen.getByText(fr.auth.reqLength).closest('li')).toHaveAttribute('data-satisfied', 'true');
    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: 'DifferentPass!1234' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.password_mismatch);
    expect(api.register).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByText('accueil privé')).toBeInTheDocument();
    expect(api.register).toHaveBeenCalledWith(
      {
        name: 'Alice Martin',
        email: 'alice@example.com',
        password: PASSWORD,
        password_confirmation: PASSWORD,
      },
      'fr',
    );
    noAuthInStorage();
  });

  it('affiche l’erreur de doublon renvoyée par le backend', async () => {
    api.register.mockRejectedValueOnce(
      Object.assign(new Error('conflict'), { code: 'email_already_used', backendMessage: '' }),
    );
    await renderRoutes(['/register'], [<Route key="register" path="/register" element={<RegisterPage />} />]);
    fireEvent.change(screen.getByLabelText(fr.auth.nameLabel), { target: { value: 'Alice Martin' } });
    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'alice@example.com' } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: PASSWORD } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitRegister }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.email_already_used);
  });
});

describe('ForgotPasswordPage et ResetPasswordPage', () => {
  it('ne prétend jamais qu’un email est envoyé quand SMTP n’est pas configuré', async () => {
    api.forgotPassword.mockResolvedValueOnce({
      delivery_configured: false,
      message: 'Aucun email n’a été envoyé car le service SMTP n’est pas configuré sur ce serveur.',
    });
    await renderRoutes(['/forgot-password'], [
      <Route key="forgot" path="/forgot-password" element={<ForgotPasswordPage />} />,
    ]);
    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'bad' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitForgot }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_email);

    fireEvent.change(screen.getByLabelText(fr.auth.emailLabel), { target: { value: 'alice@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitForgot }));
    const status = await screen.findByRole('status');
    expect(status).toHaveTextContent('Aucun email');
    expect(status).toHaveTextContent(fr.auth.forgotNotConfiguredNote);
    expect(screen.queryByText(fr.auth.forgotEmailHelp)).not.toBeInTheDocument();
    expect(api.forgotPassword).toHaveBeenCalledWith('alice@example.com', 'fr');

    api.forgotPassword.mockResolvedValueOnce({
      delivery_configured: true,
      message: fr.auth.forgotEmailHelp,
    });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitForgot }));
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(fr.auth.forgotEmailHelp);
    });
  });

  it('gère le lien manquant, la validation, le succès et le jeton invalide', async () => {
    const missing = await renderRoutes(['/reset-password'], [
      <Route key="reset" path="/reset-password" element={<ResetPasswordPage />} />,
    ]);
    expect(await screen.findByText(fr.auth.missingToken)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: fr.auth.requestNewLink })).toHaveAttribute('href', '/forgot-password');
    missing.unmount();

    api.resetPassword.mockResolvedValueOnce({ message: 'ok' });
    await renderRoutes(['/reset-password?token=token-123'], [
      <Route key="reset" path="/reset-password" element={<ResetPasswordPage />} />,
    ]);
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: 'weak' } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitReset }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.weak_password);

    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitReset }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.password_mismatch);

    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitReset }));
    expect(await screen.findByText(fr.auth.resetSuccess)).toBeInTheDocument();
    expect(api.resetPassword).toHaveBeenCalledWith(
      { token: 'token-123', password: NEW_PASSWORD, password_confirmation: NEW_PASSWORD },
      'fr',
    );
    expect(screen.getByRole('link', { name: fr.auth.backToLogin })).toHaveAttribute('href', '/login');
    expect(JSON.stringify(window.localStorage)).not.toContain('token-123');
  });

  it('affiche l’erreur de jeton expiré ou déjà utilisé et applique la langue du lien', async () => {
    const invalid = await renderRoutes(['/reset-password?token=expired-token'], [
      <Route key="reset" path="/reset-password" element={<ResetPasswordPage />} />,
    ]);
    api.resetPassword.mockRejectedValueOnce(
      Object.assign(new Error('invalid'), { code: 'invalid_reset_token', backendMessage: '' }),
    );
    fireEvent.change(screen.getByLabelText(fr.auth.passwordLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.change(screen.getByLabelText(fr.auth.passwordConfirmationLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.auth.submitReset }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.invalid_reset_token);
    invalid.unmount();

    api.resetPassword.mockResolvedValueOnce({ message: 'ok' });
    await renderRoutes(['/reset-password?token=token-ar&lang=ar'], [
      <Route key="reset" path="/reset-password" element={<ResetPasswordPage />} />,
    ]);
    await waitFor(() => {
      expect(i18n.language).toBe('ar');
      expect(document.documentElement.dir).toBe('rtl');
    });
    expect(screen.getByRole('heading', { name: ar.auth.resetTitle })).toBeInTheDocument();
  });
});

describe('Profil, menu utilisateur et garde de route', () => {
  it('garde les routes privées derrière la connexion et laisse passer un utilisateur authentifié', async () => {
    const anonymous = await renderRoutes(['/history'], [
      <Route key="protected" element={<ProtectedRoute />}>
        <Route key="history" path="/history" element={<div>historique privé</div>} />
      </Route>,
      <Route key="login" path="/login" element={<div>écran de connexion</div>} />,
    ]);
    expect(await screen.findByText('écran de connexion')).toBeInTheDocument();
    expect(screen.queryByText('historique privé')).not.toBeInTheDocument();
    anonymous.unmount();

    api.getMe.mockReset().mockResolvedValue(authPayload());
    await renderRoutes(['/history'], [
      <Route key="protected" element={<ProtectedRoute />}>
        <Route key="history" path="/history" element={<div>historique privé</div>} />
      </Route>,
      <Route key="login" path="/login" element={<div>écran de connexion</div>} />,
    ]);
    expect(await screen.findByText('historique privé')).toBeInTheDocument();
  });

  it('synchronise la langue du compte au chargement', async () => {
    api.getMe.mockReset().mockResolvedValue(authPayload({ preferences: { language: 'ar' } }));
    await renderRoutes(['/'], [<Route key="home" path="/" element={<div>contenu</div>} />]);
    await waitFor(() => {
      expect(i18n.language).toBe('ar');
      expect(document.documentElement.dir).toBe('rtl');
    });
  });

  it('met à jour le profil et le mot de passe depuis ProfilePage', async () => {
    api.getMe.mockReset().mockResolvedValue(authPayload());
    const updated = authPayload({ user: { name: 'Alice Mise À Jour' } });
    api.updateProfile.mockResolvedValue(updated);
    await renderRoutes(['/profile'], [<Route key="profile" path="/profile" element={<ProfilePage />} />]);

    const nameInput = await screen.findByLabelText(fr.profile.nameLabel);
    expect(nameInput).toHaveValue('Alice Martin');
    expect(screen.getByLabelText(fr.profile.emailLabel)).toHaveValue('alice@example.com');
    expect(screen.getByText(new RegExp(`${fr.profile.roleLabel} : ${fr.profile.roleUser}`))).toBeInTheDocument();

    fireEvent.change(nameInput, { target: { value: 'Alice Mise À Jour' } });
    fireEvent.click(screen.getByRole('button', { name: fr.profile.saveProfile }));
    expect(await screen.findByText(fr.profile.profileSaved)).toBeInTheDocument();
    expect(api.updateProfile).toHaveBeenCalledWith(
      { name: 'Alice Mise À Jour', email: 'alice@example.com' },
      'fr',
    );

    fireEvent.click(screen.getByRole('button', { name: fr.profile.changePassword }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.profile.currentPasswordRequired);

    fireEvent.change(screen.getByLabelText(fr.profile.currentPasswordLabel), { target: { value: PASSWORD } });
    fireEvent.change(screen.getByLabelText(fr.profile.newPasswordLabel), { target: { value: 'weak' } });
    fireEvent.change(screen.getByLabelText(fr.profile.confirmPasswordLabel), { target: { value: 'weak' } });
    fireEvent.click(screen.getByRole('button', { name: fr.profile.changePassword }));
    expect(await screen.findByRole('alert')).toHaveTextContent(fr.errors.weak_password);

    fireEvent.change(screen.getByLabelText(fr.profile.newPasswordLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.change(screen.getByLabelText(fr.profile.confirmPasswordLabel), { target: { value: NEW_PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: fr.profile.changePassword }));
    expect(await screen.findByText(fr.profile.passwordSaved)).toBeInTheDocument();
    expect(api.updateProfile).toHaveBeenLastCalledWith(
      {
        current_password: PASSWORD,
        new_password: NEW_PASSWORD,
        password_confirmation: NEW_PASSWORD,
      },
      'fr',
    );
  });

  it('affiche le menu utilisateur et se déconnecte vers la page de connexion', async () => {
    api.getMe.mockReset().mockResolvedValue(authPayload());
    await renderRoutes(['/'], [
      <Route key="home" path="/" element={<Header onOpenMenu={() => {}} />} />,
      <Route key="login" path="/login" element={<div>écran de connexion</div>} />,
    ]);

    const trigger = await screen.findByRole('button', { name: fr.header.userMenu });
    expect(trigger).toHaveTextContent('AM');
    expect(trigger).toHaveTextContent('Alice Martin');
    fireEvent.click(trigger);
    expect(screen.getByRole('menuitem', { name: fr.nav.profile })).toHaveAttribute('href', '/profile');
    expect(screen.getByRole('menuitem', { name: fr.nav.settings })).toHaveAttribute('href', '/settings');
    expect(screen.getByRole('menuitem', { name: fr.auth.logout })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('menuitem', { name: fr.auth.logout }));
    expect(await screen.findByText('écran de connexion')).toBeInTheDocument();
    expect(api.logout).toHaveBeenCalledWith('fr');
    noAuthInStorage();
  });
});

describe('SettingsPage authentifié', () => {
  it('charge et enregistre les préférences dans le compte sans cache partagé', async () => {
    api.getMe.mockReset().mockResolvedValue(
      authPayload({
        preferences: {
          language: 'fr',
          notification_preferences: { email: 'alice@example.com', prefer_email: true },
        },
      }),
    );
    api.updatePreferences.mockImplementation(async (payload) => {
      if (payload.language) {
        return authPayload({ preferences: { language: payload.language } });
      }
      const np = payload.notification_preferences || {};
      return authPayload({
        preferences: {
          notification_preferences: {
            email: np.email || '',
            prefer_email: Boolean(np.prefer_email),
          },
        },
      });
    });
    await renderRoutes(['/settings'], [<Route key="settings" path="/settings" element={<SettingsPage />} />]);

    const emailInput = await screen.findByLabelText(fr.settings.emailLabel);
    await waitFor(() => expect(emailInput).toHaveValue('alice@example.com'));
    expect(emailInput).toHaveAttribute('readonly');
    expect(
      screen.getByRole('checkbox', { name: new RegExp(fr.settings.preferEmailTitle) }),
    ).toBeChecked();
    expect(screen.getByText(fr.settings.accountSyncedNote)).toBeInTheDocument();
    expect(screen.getByText(/adresse vérifiée de votre compte/)).toBeInTheDocument();
    expect(await screen.findByText(fr.settings.historyEmpty)).toBeInTheDocument();
    expect(api.listNotifications).toHaveBeenCalledWith('fr', { page_size: 10 });
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();

    fireEvent.change(emailInput, { target: { value: 'new@example.com' } });
    expect(emailInput).toHaveValue('alice@example.com');
    fireEvent.click(screen.getByRole('button', { name: fr.settings.save }));
    expect(await screen.findByText(fr.settings.savedAccount)).toBeInTheDocument();
    expect(api.updatePreferences).toHaveBeenCalledWith(
      { notification_preferences: { email: 'alice@example.com', prefer_email: true } },
      'fr',
    );
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: fr.settings.reset }));
    await waitFor(() => {
      expect(api.updatePreferences).toHaveBeenLastCalledWith(
        { notification_preferences: { email: '', prefer_email: false } },
        'fr',
      );
    });
    expect(emailInput).toHaveValue('alice@example.com');

    fireEvent.click(screen.getByRole('radio', { name: /English/ }));
    await waitFor(() => {
      expect(api.updatePreferences).toHaveBeenCalledWith({ language: 'en' }, 'fr');
    });
    expect(window.localStorage.getItem('codeguard_prefs')).toBeNull();
  });
});
