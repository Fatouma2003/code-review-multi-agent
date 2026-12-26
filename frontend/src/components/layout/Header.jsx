import { Menu, ShieldCheck } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import LanguageSwitcher from '../language/LanguageSwitcher';
import UserMenu from './UserMenu';

export default function Header({ onOpenMenu }) {
  const { t } = useTranslation();
  return (
    <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/85 backdrop-blur">
      <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3 md:hidden">
          <button
            type="button"
            onClick={onOpenMenu}
            aria-label={t('common.openMenu')}
            className="rounded-xl border border-slate-200 bg-white p-2 text-slate-600 shadow-soft hover:bg-slate-50 hover:text-slate-900"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-primary-600 to-blue-600 text-white">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </div>
            <span className="text-sm font-extrabold tracking-tight text-slate-900">
              {t('common.appName')}
            </span>
          </div>
        </div>

        <div className="hidden items-center gap-2 text-sm font-medium text-slate-500 md:flex">
          <span className="inline-flex h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
          {t('common.appTagline')}
        </div>

        <div className="flex items-center gap-2">
          <LanguageSwitcher />
          <UserMenu />
        </div>
      </div>
    </header>
  );
}
