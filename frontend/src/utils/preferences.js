const PREFS_KEY = 'codeguard_prefs';

const DEFAULT_PREFS = { email: '', preferEmail: false };

export function getPreferences() {
  try {
    const raw = window.localStorage.getItem(PREFS_KEY);
    if (!raw) return { ...DEFAULT_PREFS };
    const parsed = JSON.parse(raw);
    return {
      email: typeof parsed?.email === 'string' ? parsed.email.trim() : '',
      preferEmail: Boolean(parsed?.preferEmail),
    };
  } catch {
    return { ...DEFAULT_PREFS };
  }
}

export function savePreferences(prefs) {
  try {
    window.localStorage.setItem(
      PREFS_KEY,
      JSON.stringify({
        email: String(prefs?.email || '').trim(),
        preferEmail: Boolean(prefs?.preferEmail),
      }),
    );
    return true;
  } catch {
    return false;
  }
}

export function clearPreferences() {
  try {
    window.localStorage.removeItem(PREFS_KEY);
  } catch {
    // stockage indisponible : rien à effacer
  }
}
