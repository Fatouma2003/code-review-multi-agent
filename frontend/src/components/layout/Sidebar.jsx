import {
  AlertTriangle,
  FileText,
  FlaskConical,
  History,
  LayoutDashboard,
  PlusCircle,
  Settings,
  ShieldCheck,
  UserRound,
  X,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { NavLink } from 'react-router-dom';

const MAIN_ITEMS = [
  { to: '/', key: 'dashboard', icon: LayoutDashboard, end: true },
  { to: '/new-review', key: 'newReview', icon: PlusCircle },
  { to: '/issues', key: 'issues', icon: AlertTriangle },
  { to: '/reports', key: 'reports', icon: FileText },
  { to: '/history', key: 'history', icon: History },
  { to: '/profile', key: 'profile', icon: UserRound },
  { to: '/settings', key: 'settings', icon: Settings },
];

const SECONDARY_ITEMS = [
  { to: '/evaluation', key: 'evaluation', icon: FlaskConical },
];

function NavItem({ item, onNavigate }) {
  const { t } = useTranslation();
  const Icon = item.icon;
  return (
    <NavLink
      to={item.to}
      end={item.end}
      onClick={onNavigate}
      className={({ isActive }) =>
        `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition ${
          isActive
            ? 'bg-primary-50 text-primary-800 shadow-soft ring-1 ring-primary-100'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
        }`
      }
    >
      {({ isActive }) => (
        <>
          <Icon
            className={`h-[18px] w-[18px] shrink-0 ${
              isActive ? 'text-primary-600' : 'text-slate-400 group-hover:text-slate-600'
            }`}
            aria-hidden="true"
          />
          <span className="truncate">{t(`nav.${item.key}`)}</span>
        </>
      )}
    </NavLink>
  );
}

function SidebarContent({ onNavigate }) {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 pb-6 pt-6">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-primary-600 to-blue-600 text-white shadow-sm">
          <ShieldCheck className="h-5 w-5" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <p className="truncate text-base font-extrabold tracking-tight text-slate-900">
            {t('common.appName')}
          </p>
          <p className="truncate text-[11px] font-medium text-slate-500">
            {t('common.appTagline')}
          </p>
        </div>
      </div>

      <nav aria-label={t('nav.main')} className="flex-1 space-y-1 overflow-y-auto px-3 pb-4">
        {MAIN_ITEMS.map((item) => (
          <NavItem key={item.key} item={item} onNavigate={onNavigate} />
        ))}

        <div className="px-3 pb-2 pt-6">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
            {t('nav.secondary')}
          </p>
        </div>
        {SECONDARY_ITEMS.map((item) => (
          <NavItem key={item.key} item={item} onNavigate={onNavigate} />
        ))}
      </nav>

      <div className="border-t border-slate-200/80 px-5 py-4">
        <p className="text-[11px] leading-relaxed text-slate-400">{t('footer.note')}</p>
      </div>
    </div>
  );
}

export default function Sidebar({ open, onClose }) {
  const { t } = useTranslation();
  return (
    <>
      <aside className="fixed inset-y-0 start-0 z-30 hidden w-64 border-e border-slate-200/80 bg-white/95 backdrop-blur md:block">
        <SidebarContent />
      </aside>

      {open ? (
        <div className="fixed inset-0 z-50 md:hidden" role="dialog" aria-modal="true" aria-label={t('common.menu')}>
          <button
            type="button"
            aria-label={t('common.closeMenu')}
            className="absolute inset-0 h-full w-full bg-slate-900/40 backdrop-blur-sm"
            onClick={onClose}
          />
          <div className="absolute inset-y-0 start-0 w-72 max-w-[85vw] bg-white shadow-2xl">
            <button
              type="button"
              onClick={onClose}
              aria-label={t('common.closeMenu')}
              className="absolute end-3 top-5 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
            <SidebarContent onNavigate={onClose} />
          </div>
        </div>
      ) : null}
    </>
  );
}
