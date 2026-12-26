import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import fr from './locales/fr.json';
import en from './locales/en.json';
import ar from './locales/ar.json';

export const LANGUAGES = [
  { code: 'fr', labelKey: 'settings.languageFr', shortLabel: 'FR', dir: 'ltr' },
  { code: 'en', labelKey: 'settings.languageEn', shortLabel: 'EN', dir: 'ltr' },
  { code: 'ar', labelKey: 'settings.languageAr', shortLabel: 'AR', dir: 'rtl' },
];

export const SUPPORTED_LANGUAGES = LANGUAGES.map((item) => item.code);
export const STORAGE_KEY = 'codeguard_lang';
export const DEFAULT_LANGUAGE = 'fr';

export function normalizeLanguage(value) {
  const raw = String(value || '').trim().toLowerCase().slice(0, 2);
  return SUPPORTED_LANGUAGES.includes(raw) ? raw : DEFAULT_LANGUAGE;
}

export function getStoredLanguage() {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored) return normalizeLanguage(stored);
  } catch {
    // localStorage indisponible : langue par défaut
  }
  return DEFAULT_LANGUAGE;
}

export function syncDocumentLanguage(language) {
  const lang = normalizeLanguage(language);
  const dir = lang === 'ar' ? 'rtl' : 'ltr';
  if (typeof document !== 'undefined') {
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
  }
  return dir;
}

export function isRtl(language) {
  return normalizeLanguage(language) === 'ar';
}

export function changeAppLanguage(language) {
  const lang = normalizeLanguage(language);
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // stockage indisponible : la langue reste active pour la session
  }
  syncDocumentLanguage(lang);
  if (i18n.language !== lang) {
    i18n.changeLanguage(lang);
  }
  return lang;
}

const initialLanguage = getStoredLanguage();

i18n.use(initReactI18next).init({
  resources: {
    fr: { translation: fr },
    en: { translation: en },
    ar: { translation: ar },
  },
  lng: initialLanguage,
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: SUPPORTED_LANGUAGES,
  interpolation: { escapeValue: false },
  returnNull: false,
});

syncDocumentLanguage(initialLanguage);

export default i18n;
