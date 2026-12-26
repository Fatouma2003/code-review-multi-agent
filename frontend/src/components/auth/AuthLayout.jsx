import { ShieldCheck } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Outlet } from 'react-router-dom';
import LanguageSwitcher from '../language/LanguageSwitcher';

export default function AuthLayout() {
  const { t } = useTranslation();
  return (
    <div className="relative flex min-h-screen flex-col bg-gradient-to-br from-slate-50 via-white to-primary-50/60">
      <div className="absolute end-4 top-4 z-10">
        <LanguageSwitcher />
      </div>
      <main id="main-content" className="flex flex-1 items-center justify-center px-4 py-12 sm:px-6">
        <div className="w-full max-w-lg">
          <div className="mb-6 flex flex-col items-center text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-primary-600 to-blue-600 text-white shadow-soft">
              <ShieldCheck className="h-6 w-6" aria-hidden="true" />
            </div>
            <p className="mt-3 text-lg font-extrabold tracking-tight text-slate-900">
              {t('common.appName')}
            </p>
            <p className="mt-1 text-xs font-medium text-slate-500">{t('common.appTagline')}</p>
          </div>
          <div className="card p-6 shadow-card sm:p-8">
            <Outlet />
          </div>
          <p className="mt-5 text-center text-[11px] leading-relaxed text-slate-400">
            {t('footer.note')}
          </p>
        </div>
      </main>
    </div>
  );
}
