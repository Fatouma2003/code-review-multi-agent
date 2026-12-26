import { Globe2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useLanguage } from '../../hooks/useLanguage';

export default function LanguageSwitcher({ variant = 'compact' }) {
  const { t } = useTranslation();
  const { language, languages, setLanguage } = useLanguage();

  if (variant === 'cards') {
    return (
      <div className="grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label={t('settings.languageTitle')}>
        {languages.map((item) => {
          const active = language === item.code;
          return (
            <button
              key={item.code}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => setLanguage(item.code)}
              className={`flex items-center justify-between rounded-xl border px-4 py-3 text-start text-sm font-semibold transition ${
                active
                  ? 'border-primary-500 bg-primary-50 text-primary-800 ring-2 ring-primary-500/20'
                  : 'border-slate-200 bg-white text-slate-700 hover:border-primary-300 hover:bg-slate-50'
              }`}
            >
              <span>{t(item.labelKey)}</span>
              <span className="rounded-md bg-white/80 px-1.5 py-0.5 font-mono text-[11px] uppercase text-slate-500 ring-1 ring-slate-200">
                {item.shortLabel}
              </span>
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <label className="relative inline-flex items-center">
      <span className="sr-only">{t('header.languageLabel')}</span>
      <Globe2
        className="pointer-events-none absolute start-2.5 h-4 w-4 text-slate-500"
        aria-hidden="true"
      />
      <select
        aria-label={t('header.languageLabel')}
        value={language}
        onChange={(event) => setLanguage(event.target.value)}
        className="cursor-pointer rounded-xl border border-slate-200 bg-white py-1.5 pe-2.5 ps-8 text-xs font-semibold text-slate-700 shadow-soft transition hover:border-primary-300 focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
      >
        {languages.map((item) => (
          <option key={item.code} value={item.code}>
            {item.shortLabel} · {t(item.labelKey)}
          </option>
        ))}
      </select>
    </label>
  );
}
