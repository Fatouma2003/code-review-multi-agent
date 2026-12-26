import { useCallback, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../context/AuthContext';
import {
  LANGUAGES,
  changeAppLanguage,
  isRtl,
  normalizeLanguage,
  syncDocumentLanguage,
} from '../i18n';

export function useLanguage() {
  const { i18n } = useTranslation();
  const { user, updatePreferences } = useAuth();
  const language = normalizeLanguage(i18n.resolvedLanguage || i18n.language);

  useEffect(() => {
    syncDocumentLanguage(language);
  }, [language]);

  const setLanguage = useCallback(
    (next) => {
      const lang = changeAppLanguage(next);
      if (user) {
        updatePreferences({ language: lang }).catch(() => {
          // La langue locale reste appliquée même si la synchronisation échoue.
        });
      }
      return lang;
    },
    [user, updatePreferences],
  );

  return {
    language,
    dir: isRtl(language) ? 'rtl' : 'ltr',
    rtl: isRtl(language),
    languages: LANGUAGES,
    setLanguage,
  };
}
