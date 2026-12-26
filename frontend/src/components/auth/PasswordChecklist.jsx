import { Check, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getPasswordChecks } from '../../utils/validation';

const ITEMS = [
  ['length', 'reqLength'],
  ['upper', 'reqUpper'],
  ['lower', 'reqLower'],
  ['digit', 'reqDigit'],
  ['special', 'reqSpecial'],
];

export default function PasswordChecklist({ password }) {
  const { t } = useTranslation();
  const checks = getPasswordChecks(password);
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
      <p className="text-xs font-semibold text-slate-700">{t('auth.passwordRequirementsTitle')}</p>
      <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
        {ITEMS.map(([key, labelKey]) => {
          const ok = checks[key];
          return (
            <li
              key={key}
              data-requirement={key}
              data-satisfied={ok ? 'true' : 'false'}
              className={`flex items-center gap-1.5 text-xs ${ok ? 'text-emerald-700' : 'text-slate-500'}`}
            >
              {ok ? (
                <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <X className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              <span>{t(`auth.${labelKey}`)}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
