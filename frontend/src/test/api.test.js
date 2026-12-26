import { beforeEach, describe, expect, it, vi } from 'vitest';

const { handlers, http } = vi.hoisted(() => {
  const handlers = {};
  const http = {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    interceptors: {
      request: {
        use: (onRequest) => {
          handlers.onRequest = onRequest;
        },
      },
      response: {
        use: (onFulfilled, onRejected) => {
          handlers.onFulfilled = onFulfilled;
          handlers.onRejected = onRejected;
        },
      },
    },
  };
  return { handlers, http };
});

vi.mock('axios', () => ({
  default: { create: vi.fn(() => http) },
}));

import * as api from '../services/api';
import { clearPreferences, getPreferences, savePreferences } from '../utils/preferences';
import { isValidEmail, isValidGitHubPrUrl, isValidWorkspace } from '../utils/validation';

const dict = {
  errors: {
    review_not_found: 'Analyse introuvable.',
    invalid_review_id: 'Identifiant invalide.',
  },
  common: { errorGeneric: 'Une erreur est survenue.' },
};

describe('service API', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    api.clearCsrfToken();
  });

  it('configure les cookies et ajoute le jeton CSRF en mémoire aux mutations', () => {
    api.setCsrfToken('csrf-memory');
    const postConfig = handlers.onRequest({ method: 'post', headers: {} });
    expect(postConfig.headers['X-CSRF-Token']).toBe('csrf-memory');
    expect(api.getCsrfToken()).toBe('csrf-memory');
    const putConfig = handlers.onRequest({ method: 'PUT', headers: {} });
    expect(putConfig.headers['X-CSRF-Token']).toBe('csrf-memory');
    const getConfig = handlers.onRequest({ method: 'get', headers: {} });
    expect(getConfig.headers['X-CSRF-Token']).toBeUndefined();
    api.clearCsrfToken();
    const cleared = handlers.onRequest({ method: 'post', headers: {} });
    expect(cleared.headers['X-CSRF-Token']).toBeUndefined();
  });

  it('expose les appels d’authentification sans stocker de jeton dans localStorage', async () => {
    http.post.mockResolvedValue({
      data: { authenticated: true, user: { id: 1 }, csrf_token: 'csrf-login' },
    });
    const login = await api.login('alice@example.com', 'StrongPass!1234', 'en');
    expect(login.csrf_token).toBe('csrf-login');
    expect(api.getCsrfToken()).toBe('csrf-login');
    expect(http.post).toHaveBeenLastCalledWith(
      '/auth/login',
      { email: 'alice@example.com', password: 'StrongPass!1234', language: 'en' },
      { params: { lang: 'en' } },
    );

    http.get.mockResolvedValue({ data: { authenticated: true, csrf_token: 'csrf-me' } });
    await api.getMe('fr');
    expect(http.get).toHaveBeenLastCalledWith('/auth/me', { params: { lang: 'fr' } });
    expect(api.getCsrfToken()).toBe('csrf-me');

    http.put.mockResolvedValue({ data: { csrf_token: 'csrf-put' } });
    await api.updatePreferences({ language: 'ar' }, 'ar');
    expect(http.put).toHaveBeenLastCalledWith(
      '/auth/preferences',
      { language: 'ar' },
      { params: { lang: 'ar' } },
    );
    await api.updateProfile({ name: 'Alice' }, 'fr');
    expect(http.put).toHaveBeenLastCalledWith(
      '/auth/profile',
      { name: 'Alice' },
      { params: { lang: 'fr' } },
    );

    http.post.mockResolvedValueOnce({ data: { logged_out: true } });
    await api.logout('fr');
    expect(http.post).toHaveBeenLastCalledWith('/auth/logout', null, { params: { lang: 'fr' } });
    expect(api.getCsrfToken()).toBeNull();
    expect(window.localStorage.length).toBe(0);
  });

  it('appelle les routes REST avec la langue et les paramètres attendus', async () => {
    http.get.mockResolvedValue({ data: { ok: true } });
    http.post.mockResolvedValue({ data: { id: 'rev-1' } });

    expect(await api.getConfig('en')).toEqual({ ok: true });
    expect(http.get).toHaveBeenLastCalledWith('/config', { params: { lang: 'en' } });

    await api.getDashboard('ar');
    expect(http.get).toHaveBeenLastCalledWith('/dashboard', { params: { lang: 'ar' } });

    await api.listReviews('fr', '  shop  ');
    expect(http.get).toHaveBeenLastCalledWith('/reviews', { params: { lang: 'fr', q: 'shop' } });

    await api.listReviews('fr', '   ');
    expect(http.get).toHaveBeenLastCalledWith('/reviews', { params: { lang: 'fr' } });

    await api.listReviews('en', 'shop', {
      repository: 'demo/shop',
      pr: '42',
      status: 'done',
      result: 'attention_required',
      partial: '1',
      date_from: '2026-12-01',
      date_to: '2026-12-31',
      page: 2,
      page_size: 20,
      ignored: 'x',
    });
    expect(http.get).toHaveBeenLastCalledWith('/reviews', {
      params: {
        lang: 'en',
        q: 'shop',
        repository: 'demo/shop',
        pr: '42',
        status: 'done',
        result: 'attention_required',
        partial: '1',
        date_from: '2026-12-01',
        date_to: '2026-12-31',
        page: 2,
        page_size: 20,
      },
    });

    await api.getReview('rev/1', 'en');
    expect(http.get).toHaveBeenLastCalledWith('/reviews/rev%2F1', { params: { lang: 'en' } });

    await api.getReviewStatus('rev-1', 'fr');
    expect(http.get).toHaveBeenLastCalledWith('/reviews/rev-1/status', { params: { lang: 'fr' } });

    await api.getReviewReports('rev-1', 'fr');
    expect(http.get).toHaveBeenLastCalledWith('/reviews/rev-1/reports', { params: { lang: 'fr' } });

    await api.getRawReport('rev-1', 'security', 'ar');
    expect(http.get).toHaveBeenLastCalledWith('/reviews/rev-1/reports/security', { params: { lang: 'ar' } });

    const precheck = await api.precheckReview({ pr_url: 'https://github.com/demo/shop/pull/42' }, 'fr');
    expect(precheck).toEqual({ id: 'rev-1' });
    expect(http.post).toHaveBeenLastCalledWith(
      '/reviews/precheck',
      { pr_url: 'https://github.com/demo/shop/pull/42', language: 'fr' },
      { params: { lang: 'fr' } },
    );

    const created = await api.createReview({ pr_url: 'https://github.com/demo/shop/pull/42' }, 'en');
    expect(created).toEqual({ id: 'rev-1' });
    expect(http.post).toHaveBeenLastCalledWith(
      '/reviews',
      { pr_url: 'https://github.com/demo/shop/pull/42', language: 'en' },
      { params: { lang: 'en' } },
    );

    await api.getBenchmarks('fr');
    expect(http.get).toHaveBeenLastCalledWith('/benchmarks', { params: { lang: 'fr' } });

    await api.getBenchmarkTask('cls', 'fr');
    expect(http.get).toHaveBeenLastCalledWith('/benchmarks/cls', { params: { lang: 'fr' } });

    await api.getBenchmarkReport('cls', 'codereviewer_cls', 'fr');
    expect(http.get).toHaveBeenLastCalledWith('/benchmarks/cls/codereviewer_cls', { params: { lang: 'fr' } });

    await api.getBenchmarkInstance('cls', 'codereviewer_cls', 3, 'en');
    expect(http.get).toHaveBeenLastCalledWith('/benchmarks/cls/codereviewer_cls/instance/3', {
      params: { lang: 'en' },
    });
  });

  it('construit des URL de téléchargement encodées et localisées', () => {
    expect(api.pdfUrl('demo_shop_42-abcd1234', 'security', 'fr')).toBe(
      '/api/reviews/demo_shop_42-abcd1234/reports/security/pdf?lang=fr',
    );
    expect(api.pdfUrl('demo_shop_42-abcd1234', 'full', 'ar', true)).toBe(
      '/api/reviews/demo_shop_42-abcd1234/reports/full/pdf?lang=ar&inline=1',
    );
    expect(api.pdfUrl('a/b', 'debt', 'en')).toBe('/api/reviews/a%2Fb/reports/debt/pdf?lang=en');
    expect(api.jsonDownloadUrl('a/b', 'security')).toBe('/api/reviews/a%2Fb/download?type=security');
    expect(api.zipDownloadUrl('rev-1')).toBe('/api/reviews/rev-1/download');
  });

  it('normalise les erreurs backend sans exposer de structure brute', async () => {
    const backend = Object.assign(new Error('Request failed with status code 404'), {
      response: {
        status: 404,
        data: { error: { code: 'review_not_found', message: 'Analyse introuvable.', details: { id: 'x' } } },
      },
    });
    await expect(handlers.onRejected(backend)).rejects.toMatchObject({
      message: 'Analyse introuvable.',
      status: 404,
      code: 'review_not_found',
      backendMessage: 'Analyse introuvable.',
      details: { id: 'x' },
    });

    const timeout = Object.assign(new Error('timeout'), { code: 'ECONNABORTED' });
    await expect(handlers.onRejected(timeout)).rejects.toMatchObject({ code: 'timeout', status: null });

    const network = new Error('Network Error');
    await expect(handlers.onRejected(network)).rejects.toMatchObject({ code: 'network', status: null });

    const generic = { response: { status: 500, data: {} } };
    await expect(handlers.onRejected(generic)).rejects.toMatchObject({ status: 500, code: 'generic' });

    expect(handlers.onFulfilled({ data: { ok: true } })).toEqual({ data: { ok: true } });
  });

  it('traduit les erreurs connues et retombe sur le message backend ou générique', () => {
    const translate = (key, options) => {
      const parts = key.split('.');
      let value = dict;
      for (const part of parts) value = value?.[part];
      return typeof value === 'string' ? value : options?.defaultValue ?? key;
    };

    expect(api.getErrorMessage({ code: 'review_not_found', backendMessage: 'x' }, translate)).toBe(
      'Analyse introuvable.',
    );
    expect(api.getErrorMessage({ code: 'unknown_code', backendMessage: 'Message serveur.' }, translate)).toBe(
      'Message serveur.',
    );
    expect(api.getErrorMessage({ code: 'unknown_code', backendMessage: '' }, translate)).toBe(
      'Une erreur est survenue.',
    );
    expect(api.getErrorMessage({ code: 'unknown_code' }, translate)).toBe('Une erreur est survenue.');
    expect(api.getErrorMessage({ code: 'review_not_found' })).toBe('Error');

    expect(api.isAbortError({ name: 'CanceledError' })).toBe(true);
    expect(api.isAbortError({ code: 'ERR_CANCELED' })).toBe(true);
    expect(api.isAbortError(new Error('x'))).toBe(false);
  });
});

describe('validation des formulaires', () => {
  it('valide les adresses email avec les mêmes règles que le backend', () => {
    expect(isValidEmail('dev@example.com')).toBe(true);
    expect(isValidEmail('  dev.user+code@sub.example.org  ')).toBe(true);
    expect(isValidEmail('')).toBe(false);
    expect(isValidEmail('pas-un-email')).toBe(false);
    expect(isValidEmail('a@b')).toBe(false);
    expect(isValidEmail('a..b@example.com')).toBe(false);
    expect(isValidEmail('.a@example.com')).toBe(false);
    expect(isValidEmail('a@example..com')).toBe(false);
    expect(isValidEmail('a@b@example.com')).toBe(false);
    expect(isValidEmail('dev@example.com\r\nBcc: x@y.com')).toBe(false);
    expect(isValidEmail(null)).toBe(false);
  });

  it('valide uniquement les URL de Pull Request GitHub', () => {
    expect(isValidGitHubPrUrl('https://github.com/demo/shop/pull/42')).toBe(true);
    expect(isValidGitHubPrUrl('  https://github.com/demo/shop/pull/42/files  ')).toBe(false);
    expect(isValidGitHubPrUrl('http://github.com/demo/shop/pull/42')).toBe(false);
    expect(isValidGitHubPrUrl('https://gitlab.com/demo/shop/pull/42')).toBe(false);
    expect(isValidGitHubPrUrl('https://github.com/demo/shop/issues/42')).toBe(false);
    expect(isValidGitHubPrUrl('https://github.com/demo/shop/pull/abc')).toBe(false);
    expect(isValidGitHubPrUrl('https://github.com/demo/shop/pull/42/')).toBe(true);
    expect(isValidGitHubPrUrl('')).toBe(false);
    expect(isValidGitHubPrUrl('not a url')).toBe(false);
  });

  it('valide le workspace optionnel sans traversée de chemin', () => {
    expect(isValidWorkspace('')).toBe(true);
    expect(isValidWorkspace('   ')).toBe(true);
    expect(isValidWorkspace('shop-repo_1.0')).toBe(true);
    expect(isValidWorkspace('../evil')).toBe(false);
    expect(isValidWorkspace('a/../b')).toBe(false);
    expect(isValidWorkspace('a/b')).toBe(false);
    expect(isValidWorkspace('-dash')).toBe(false);
    expect(isValidWorkspace('x'.repeat(81))).toBe(false);
  });
});

describe('préférences locales', () => {
  it('mémorise, relit et efface les préférences de notification', () => {
    expect(getPreferences()).toEqual({ email: '', preferEmail: false });

    expect(savePreferences({ email: '  dev@example.com  ', preferEmail: true })).toBe(true);
    expect(getPreferences()).toEqual({ email: 'dev@example.com', preferEmail: true });
    expect(JSON.parse(window.localStorage.getItem('codeguard_prefs'))).toEqual({
      email: 'dev@example.com',
      preferEmail: true,
    });

    clearPreferences();
    expect(getPreferences()).toEqual({ email: '', preferEmail: false });

    window.localStorage.setItem('codeguard_prefs', '{bad json');
    expect(getPreferences()).toEqual({ email: '', preferEmail: false });
  });
});
