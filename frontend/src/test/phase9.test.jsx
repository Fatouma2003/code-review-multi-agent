import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import NotificationSection from '../components/notifications/NotificationSection';
import NotificationHistorySection from '../components/settings/NotificationHistorySection';
import SmtpSettingsSection from '../components/settings/SmtpSettingsSection';
import { AuthProvider } from '../context/AuthContext';
import i18n from '../i18n';
import fr from '../i18n/locales/fr.json';
import NewReviewPage from '../pages/NewReviewPage';
import SettingsPage from '../pages/SettingsPage';
import { formatDate } from '../utils/format';
import { renderWithRouter } from './helpers';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getMe: vi.fn(),
    getConfig: vi.fn(),
    updatePreferences: vi.fn(),
    logout: vi.fn(),
    listNotifications: vi.fn(),
    getSmtpConfig: vi.fn(),
    saveSmtpConfig: vi.fn(),
    disableSmtpConfig: vi.fn(),
    testSmtpConnection: vi.fn(),
    sendSmtpTestEmail: vi.fn(),
  };
});

import * as api from '../services/api';

const USER = {
  id: 1,
  name: 'Alice Martin',
  email: 'alice@example.com',
  role: 'user',
  created_at: '2026-12-20T10:00:00+00:00',
  updated_at: '2026-12-20T10:00:00+00:00',
  is_active: true,
};

const CONFIG = {
  app_name: 'CodeGuard AI',
  language: 'fr',
  supported_languages: ['fr', 'en', 'ar'],
  default_language: 'fr',
  max_llm_calls_default: 20,
  max_llm_calls_limit: 100,
  dataset_pipeline_enabled: false,
  features: { pdf: true, notifications: true, benchmarks: true, auth: true },
  password_requirements: { min_length: 12, max_length: 128 },
  notes: {},
};

const SMTP_CONFIG = {
  enabled: true,
  configured: true,
  available: true,
  source: 'admin',
  host: 'smtp.example.com',
  port: 587,
  from_addr: 'no-reply@example.com',
  from_name: 'CodeGuard AI',
  username: 'bot@example.com',
  password_configured: true,
  security: 'starttls',
  insecure_local: false,
  warning: null,
  last_check_at: '2026-12-26T10:00:00+00:00',
  last_check_ok: true,
  last_check_error: null,
  updated_at: '2026-12-26T09:00:00+00:00',
};

const EMPTY_SMTP = {
  ...SMTP_CONFIG,
  enabled: false,
  configured: false,
  available: false,
  source: 'none',
  host: '',
  from_addr: '',
  username: '',
  password_configured: false,
  last_check_at: null,
  last_check_ok: null,
  updated_at: null,
};

function authPayload({ user = USER, csrf_token = 'csrf-memory' } = {}) {
  return {
    authenticated: true,
    user,
    preferences: {
      language: 'fr',
      notification_preferences: { email: user.email, prefer_email: false },
      created_at: '2026-12-20T10:00:00+00:00',
      updated_at: '2026-12-20T10:00:00+00:00',
    },
    csrf_token,
    session_expires_at: '2026-12-26T10:00:00+00:00',
  };
}

async function renderWithAuth(ui) {
  let result;
  await act(async () => {
    result = render(
      <AuthProvider>
        <MemoryRouter
          initialEntries={['/']}
          future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
        >
          {ui}
        </MemoryRouter>
      </AuthProvider>,
    );
  });
  return result;
}

beforeEach(async () => {
  vi.clearAllMocks();
  await act(async () => {
    await i18n.changeLanguage('fr');
  });
  api.getMe.mockRejectedValue(
    Object.assign(new Error('auth required'), { code: 'auth_required' }),
  );
  api.getConfig.mockResolvedValue(CONFIG);
  api.listNotifications.mockResolvedValue({ items: [], total: 0 });
  api.getSmtpConfig.mockResolvedValue({ smtp: EMPTY_SMTP, language: 'fr' });
});

describe('SmtpSettingsSection (administrateur)', () => {
  it('charge la configuration sans préremplir le mot de passe puis sauvegarde, teste et désactive', async () => {
    api.getSmtpConfig.mockResolvedValue({ smtp: SMTP_CONFIG, language: 'fr' });
    const updated = {
      ...SMTP_CONFIG,
      host: 'smtp2.example.com',
      security: 'ssl',
      password_configured: true,
    };
    api.saveSmtpConfig.mockResolvedValue({ message: fr.settings.smtp.saved, smtp: updated });
    api.testSmtpConnection.mockResolvedValue({
      message: fr.settings.smtp.connectionOk,
      smtp: { ...updated, last_check_ok: true, last_check_at: '2026-12-26T11:00:00+00:00' },
    });
    api.sendSmtpTestEmail.mockResolvedValue({
      message: fr.settings.smtp.testEmailSent,
      smtp: updated,
    });
    api.disableSmtpConfig.mockResolvedValue({
      message: fr.settings.smtp.disabledOk,
      smtp: { ...updated, enabled: false, configured: false, available: false },
    });

    render(<SmtpSettingsSection language="fr" adminEmail="admin@example.com" />);
    await waitFor(() => expect(api.getSmtpConfig).toHaveBeenCalledWith('fr'));

    expect(
      await screen.findByRole('heading', { name: fr.settings.smtp.title }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(fr.settings.smtp.host)).toHaveValue('smtp.example.com');
    expect(screen.getByLabelText(fr.settings.smtp.port)).toHaveValue(587);
    expect(screen.getByLabelText(fr.settings.smtp.fromAddr)).toHaveValue('no-reply@example.com');
    expect(screen.getByLabelText(fr.settings.smtp.fromName)).toHaveValue('CodeGuard AI');
    expect(screen.getByLabelText(fr.settings.smtp.username)).toHaveValue('bot@example.com');
    const passwordInput = screen.getByLabelText(fr.settings.smtp.password);
    expect(passwordInput).toHaveValue('');
    expect(passwordInput).toHaveAttribute(
      'placeholder',
      fr.settings.smtp.passwordKeepPlaceholder,
    );
    expect(screen.getByText(fr.settings.smtp.available)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.smtp.passwordConfiguredShort)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.smtp.lastCheckOk)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('UltraSecret');

    fireEvent.change(screen.getByLabelText(fr.settings.smtp.host), {
      target: { value: 'smtp2.example.com' },
    });
    fireEvent.change(passwordInput, { target: { value: 'NewAppPassword!' } });
    fireEvent.change(screen.getByLabelText(fr.settings.smtp.security), {
      target: { value: 'ssl' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.save }));

    await waitFor(() => {
      expect(api.saveSmtpConfig).toHaveBeenCalledWith(
        {
          host: 'smtp2.example.com',
          port: 587,
          from_addr: 'no-reply@example.com',
          from_name: 'CodeGuard AI',
          username: 'bot@example.com',
          security: 'ssl',
          enabled: true,
          password: 'NewAppPassword!',
        },
        'fr',
      );
    });
    expect(await screen.findByText(fr.settings.smtp.saved)).toBeInTheDocument();
    expect(screen.getByLabelText(fr.settings.smtp.password)).toHaveValue('');

    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.testConnection }));
    await waitFor(() => expect(api.testSmtpConnection).toHaveBeenCalledWith('fr'));
    expect(await screen.findByText(fr.settings.smtp.connectionOk)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.sendTest }));
    await waitFor(() =>
      expect(api.sendSmtpTestEmail).toHaveBeenCalledWith('admin@example.com', 'fr'),
    );
    expect(
      await screen.findByText(
        fr.settings.smtp.testEmailSent.replace('{{email}}', 'admin@example.com'),
      ),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.disable }));
    await waitFor(() => expect(api.disableSmtpConfig).toHaveBeenCalledWith('fr'));
    expect(await screen.findByText(fr.settings.smtp.disabledOk)).toBeInTheDocument();
    expect(screen.getByText(fr.settings.smtp.unavailable)).toBeInTheDocument();
  });

  it('refuse la désactivation TLS hors localhost et signale les erreurs avant sauvegarde', async () => {
    api.saveSmtpConfig.mockResolvedValue({
      message: fr.settings.smtp.saved,
      smtp: { ...EMPTY_SMTP, enabled: true, configured: true, available: true, source: 'admin' },
    });

    render(<SmtpSettingsSection language="fr" adminEmail="admin@example.com" />);
    await screen.findByText(fr.settings.smtp.sourceNone);

    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.testConnection }));
    expect(await screen.findByText(fr.settings.smtp.notConfiguredTest)).toBeInTheDocument();
    expect(api.testSmtpConnection).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(fr.settings.smtp.host), {
      target: { value: 'smtp.example.com' },
    });
    fireEvent.change(screen.getByLabelText(fr.settings.smtp.fromAddr), {
      target: { value: 'no-reply@example.com' },
    });
    fireEvent.change(screen.getByLabelText(fr.settings.smtp.security), {
      target: { value: 'none' },
    });
    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.save }));
    expect(await screen.findByText(fr.errors.smtp_insecure_not_allowed)).toBeInTheDocument();
    expect(api.saveSmtpConfig).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(fr.settings.smtp.host), {
      target: { value: 'localhost' },
    });
    expect(screen.getByText(fr.settings.smtp.insecureLocalWarning)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: fr.settings.smtp.save }));
    await waitFor(() =>
      expect(api.saveSmtpConfig).toHaveBeenCalledWith(
        {
          host: 'localhost',
          port: 587,
          from_addr: 'no-reply@example.com',
          from_name: 'CodeGuard AI',
          username: '',
          security: 'none',
          enabled: true,
        },
        'fr',
      ),
    );
  });
});

describe('NotificationHistorySection', () => {
  it('affiche les notifications masquées avec statut, type, date et lien vers l’analyse', async () => {
    const date = '2026-12-26T10:00:00+00:00';
    api.listNotifications.mockResolvedValue({
      total: 3,
      items: [
        {
          review_id: 'demo_shop_42-abcd1234',
          project_name: 'demo/shop',
          date,
          recipient_email_masked: 'a***@example.com',
          type: 'analysis_finished',
          type_label: "Fin d'analyse",
          status: 'sent',
          status_label: 'Envoyée',
        },
        {
          review_id: 'org_tool_7-12345678',
          project_name: 'org/tool',
          date,
          recipient_email_masked: 'a***@example.com',
          type: 'analysis_finished',
          type_label: "Fin d'analyse",
          status: 'failed',
          status_label: 'Échec',
        },
        {
          review_id: 'demo_shop_43-99999999',
          project_name: 'demo/shop',
          date,
          recipient_email_masked: 'a***@example.com',
          type: 'analysis_finished',
          type_label: "Fin d'analyse",
          status: 'pending',
          status_label: 'En attente',
        },
      ],
    });

    renderWithRouter(<NotificationHistorySection language="fr" />, {
      route: '/settings',
      path: '/settings',
    });
    expect(api.listNotifications).toHaveBeenCalledWith('fr', { page_size: 10 });
    expect(await screen.findByText(fr.settings.historyTitle)).toBeInTheDocument();
    expect(screen.getAllByText('demo/shop')).toHaveLength(2);
    expect(screen.getAllByText('a***@example.com')).toHaveLength(3);
    expect(screen.getByText('Envoyée')).toBeInTheDocument();
    expect(screen.getByText('Échec')).toBeInTheDocument();
    expect(screen.getByText('En attente')).toBeInTheDocument();
    expect(document.body.textContent).toContain(formatDate(date, 'fr'));
    expect(document.body.textContent).not.toContain('alice@example.com');
    const links = screen
      .getAllByRole('link', { name: fr.settings.historyView })
      .map((link) => link.getAttribute('href'));
    expect(links).toContain('/reports?review=demo_shop_42-abcd1234');
    expect(links).toContain('/reports?review=org_tool_7-12345678');
  });
});

describe('SettingsPage et isolation administrateur', () => {
  it('réserve la section SMTP aux administrateurs tout en affichant l’historique à l’utilisateur', async () => {
    api.getMe.mockResolvedValue(authPayload({ user: { ...USER, role: 'admin', email: 'admin@example.com' } }));
    const admin = await renderWithAuth(
      <Routes>
        <Route path="/" element={<SettingsPage />} />
      </Routes>,
    );
    expect(
      await screen.findByRole('heading', { name: fr.settings.smtp.title }),
    ).toBeInTheDocument();
    expect(api.getSmtpConfig).toHaveBeenCalledWith('fr');
    admin.unmount();

    vi.clearAllMocks();
    api.getMe.mockResolvedValue(authPayload());
    api.getConfig.mockResolvedValue(CONFIG);
    api.listNotifications.mockResolvedValue({ items: [], total: 0 });
    await renderWithAuth(
      <Routes>
        <Route path="/" element={<SettingsPage />} />
      </Routes>,
    );
    expect(await screen.findByText(fr.settings.historyTitle)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: fr.settings.smtp.title })).not.toBeInTheDocument();
    expect(api.getSmtpConfig).not.toHaveBeenCalled();
  });
});

describe('NotificationSection et compte connecté', () => {
  it('utilise l’adresse vérifiée du compte en lecture seule sans permettre sa modification', () => {
    const onEmailChange = vi.fn();
    render(
      <NotificationSection
        enabled
        onEnabledChange={() => {}}
        email=""
        onEmailChange={onEmailChange}
        smtpConfigured
        accountEmail="alice@example.com"
        emailReadOnly
      />,
    );
    const checkbox = screen.getByRole('checkbox', { name: /M’envoyer un email/ });
    const input = screen.getByLabelText(/Adresse email/);
    expect(checkbox).toBeChecked();
    expect(input).toHaveValue('alice@example.com');
    expect(input).toHaveAttribute('readonly');
    fireEvent.change(input, { target: { value: 'other@example.com' } });
    expect(onEmailChange).not.toHaveBeenCalled();
    expect(
      screen.getByText(
        fr.notification.verifiedAccountHint.replace('{{email}}', 'alice@example.com'),
      ),
    ).toBeInTheDocument();
  });

  it('intègre la page Nouvelle analyse avec l’email du compte et désactive la notification sans SMTP', async () => {
    api.getMe.mockResolvedValue(authPayload());
    api.getConfig.mockResolvedValue({
      ...CONFIG,
      features: { ...CONFIG.features, notifications: false },
    });
    await renderWithAuth(
      <Routes>
        <Route path="/" element={<NewReviewPage />} />
      </Routes>,
    );
    await waitFor(() => expect(api.getConfig).toHaveBeenCalledWith('fr'));
    const checkbox = await screen.findByRole('checkbox', { name: /M’envoyer un email/ });
    const emailInput = screen.getByLabelText(/Adresse email/);
    await waitFor(() => expect(emailInput).toHaveValue('alice@example.com'));
    expect(checkbox).not.toBeChecked();
    expect(checkbox).toBeDisabled();
    expect(emailInput).toBeDisabled();
    expect(screen.getByText(/ne peut pas être activée/)).toBeInTheDocument();
  });
});
