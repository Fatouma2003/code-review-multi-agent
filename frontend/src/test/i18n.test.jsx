import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import i18n, {
  DEFAULT_LANGUAGE,
  STORAGE_KEY,
  changeAppLanguage,
  getStoredLanguage,
  isRtl,
  normalizeLanguage,
} from '../i18n';
import fr from '../i18n/locales/fr.json';
import en from '../i18n/locales/en.json';
import ar from '../i18n/locales/ar.json';
import LanguageSwitcher from '../components/language/LanguageSwitcher';
import { renderWithRouter } from './helpers';

function flatten(obj, prefix = '') {
  return Object.entries(obj).flatMap(([key, value]) => {
    const full = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      return flatten(value, full);
    }
    return [[full, value]];
  });
}

describe('internationalisation', () => {
  beforeEach(async () => {
    await act(async () => {
      await changeAppLanguage(DEFAULT_LANGUAGE);
    });
  });

  it('démarre en français par défaut avec un document LTR', () => {
    expect(i18n.language).toBe('fr');
    expect(document.documentElement.lang).toBe('fr');
    expect(document.documentElement.dir).toBe('ltr');
    expect(i18n.t('dashboard.title')).toBe(fr.dashboard.title);
    expect(i18n.t('common.appName')).toBe('CodeGuard AI');
  });

  it('normalise les langues non supportées vers le français', () => {
    expect(normalizeLanguage('EN')).toBe('en');
    expect(normalizeLanguage('ar-SA')).toBe('ar');
    expect(normalizeLanguage('de')).toBe('fr');
    expect(normalizeLanguage('')).toBe('fr');
    expect(normalizeLanguage(null)).toBe('fr');
    expect(isRtl('ar')).toBe(true);
    expect(isRtl('en')).toBe(false);
    expect(isRtl('de')).toBe(false);
  });

  it('persiste la langue et adapte le document en arabe RTL', async () => {
    await act(async () => {
      changeAppLanguage('ar');
    });
    expect(i18n.language).toBe('ar');
    expect(document.documentElement.lang).toBe('ar');
    expect(document.documentElement.dir).toBe('rtl');
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('ar');
    expect(getStoredLanguage()).toBe('ar');
    expect(i18n.t('dashboard.title')).toBe(ar.dashboard.title);
    expect(i18n.t('dashboard.title')).not.toBe(fr.dashboard.title);

    await act(async () => {
      changeAppLanguage('en');
    });
    expect(document.documentElement.lang).toBe('en');
    expect(document.documentElement.dir).toBe('ltr');
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('en');
    expect(i18n.t('dashboard.title')).toBe(en.dashboard.title);
  });

  it('bascule la langue depuis le sélecteur de l’en-tête', async () => {
    renderWithRouter(<LanguageSwitcher />);
    const select = screen.getByRole('combobox', { name: /langue/i });
    expect(select).toHaveValue('fr');

    fireEvent.change(select, { target: { value: 'ar' } });

    await waitFor(() => {
      expect(i18n.language).toBe('ar');
      expect(document.documentElement.dir).toBe('rtl');
    });
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('ar');
    expect(select).toHaveValue('ar');

    fireEvent.change(select, { target: { value: 'fr' } });

    await waitFor(() => {
      expect(i18n.language).toBe('fr');
      expect(document.documentElement.dir).toBe('ltr');
    });
  });

  it('fournit les mêmes clés non vides dans les trois langues', () => {
    const frKeys = flatten(fr).map(([key]) => key).sort();
    const enEntries = flatten(en);
    const arEntries = flatten(ar);
    expect(enEntries.map(([key]) => key).sort()).toEqual(frKeys);
    expect(arEntries.map(([key]) => key).sort()).toEqual(frKeys);
    for (const [key, value] of [...flatten(fr), ...enEntries, ...arEntries]) {
      expect(typeof value, `valeur texte pour ${key}`).toBe('string');
      expect(String(value).trim().length, `valeur non vide pour ${key}`).toBeGreaterThan(0);
    }
    expect(enEntries.length).toBe(frKeys.length);
    expect(arEntries.length).toBe(frKeys.length);
    expect(frKeys.length).toBeGreaterThan(300);
  });
});
