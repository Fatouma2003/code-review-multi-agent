import { useEffect, useRef, useState } from 'react';
import { ChevronDown, LogOut, Settings, UserRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';

function initialsFor(user) {
  const name = String(user?.name || '').trim();
  if (name) {
    const parts = name.split(/\s+/).filter(Boolean);
    const letters = parts.slice(0, 2).map((part) => part[0]);
    return letters.join('').toUpperCase() || '?';
  }
  const email = String(user?.email || '').trim();
  return email ? email[0].toUpperCase() : '?';
}

export default function UserMenu() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const containerRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const handlePointer = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const handleKey = (event) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handlePointer);
    document.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('mousedown', handlePointer);
      document.removeEventListener('keydown', handleKey);
    };
  }, [open]);

  if (!user) return null;

  const handleLogout = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await logout();
    } catch {
      // La session locale est effacée même si l'appel réseau échoue.
    } finally {
      setBusy(false);
      setOpen(false);
      navigate('/login', { replace: true });
    }
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('header.userMenu')}
        className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white py-1.5 pe-2 ps-1.5 text-start shadow-soft transition hover:border-primary-300 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-primary-500/30"
      >
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary-100 text-xs font-extrabold text-primary-800">
          {initialsFor(user)}
        </span>
        <span className="hidden max-w-[9rem] truncate text-xs font-bold text-slate-800 sm:block">
          {user.name || user.email}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-slate-400 transition ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>

      {open ? (
        <div
          role="menu"
          aria-label={t('header.userMenu')}
          className="absolute end-0 z-40 mt-2 w-64 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-card"
        >
          <div className="border-b border-slate-100 px-4 py-3">
            <p className="truncate text-sm font-bold text-slate-900">{user.name || t('common.unknown')}</p>
            <p className="truncate text-xs text-slate-500" dir="ltr">{user.email}</p>
            <p className="mt-1 text-[11px] font-semibold text-slate-400">
              {user.role === 'admin' ? t('profile.roleAdmin') : t('profile.roleUser')}
            </p>
          </div>
          <div className="p-1.5">
            <Link
              to="/profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100 hover:text-slate-900"
            >
              <UserRound className="h-4 w-4 text-slate-400" aria-hidden="true" />
              {t('nav.profile')}
            </Link>
            <Link
              to="/settings"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100 hover:text-slate-900"
            >
              <Settings className="h-4 w-4 text-slate-400" aria-hidden="true" />
              {t('nav.settings')}
            </Link>
            <button
              type="button"
              role="menuitem"
              onClick={handleLogout}
              disabled={busy}
              className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-start text-sm font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-60"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              {busy ? t('auth.loggingOut') : t('auth.logout')}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
