import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { changeAppLanguage, normalizeLanguage } from '../i18n';
import * as api from '../services/api';

const AuthContext = createContext(null);

function unsupported() {
  return Promise.reject(new Error('AuthProvider is not mounted'));
}

const FALLBACK = {
  user: null,
  preferences: null,
  loading: false,
  error: '',
  login: unsupported,
  register: unsupported,
  logout: unsupported,
  refresh: unsupported,
  updateProfile: unsupported,
  updatePreferences: unsupported,
};

export function useAuth() {
  return useContext(AuthContext) || FALLBACK;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [preferences, setPreferences] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const clearSession = useCallback(() => {
    api.clearCsrfToken();
    setUser(null);
    setPreferences(null);
  }, []);

  const applyPayload = useCallback((payload) => {
    if (payload?.csrf_token) api.setCsrfToken(payload.csrf_token);
    setUser(payload?.user || null);
    setPreferences(payload?.preferences || null);
    setError('');
    return payload;
  }, []);

  useEffect(() => {
    api.setAuthFailureHandler(clearSession);
    return () => api.setAuthFailureHandler(null);
  }, [clearSession]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const payload = await api.getMe();
        if (active) applyPayload(payload);
      } catch (err) {
        if (active) {
          clearSession();
          if (err?.code && err.code !== 'auth_required') {
            setError(err.backendMessage || '');
          }
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [applyPayload, clearSession]);

  useEffect(() => {
    if (preferences?.language) {
      changeAppLanguage(normalizeLanguage(preferences.language));
    }
  }, [preferences?.language]);

  const refresh = useCallback(async () => {
    try {
      const payload = await api.getMe();
      applyPayload(payload);
      return payload;
    } catch (err) {
      clearSession();
      throw err;
    }
  }, [applyPayload, clearSession]);

  const login = useCallback(
    async ({ email, password, language = 'fr' }) => {
      const payload = await api.login(email, password, normalizeLanguage(language));
      applyPayload(payload);
      return payload;
    },
    [applyPayload],
  );

  const register = useCallback(
    async ({ name, email, password, password_confirmation, language = 'fr' }) => {
      const payload = await api.register(
        { name, email, password, password_confirmation },
        normalizeLanguage(language),
      );
      applyPayload(payload);
      return payload;
    },
    [applyPayload],
  );

  const logout = useCallback(async () => {
    const language = normalizeLanguage(preferences?.language || 'fr');
    try {
      await api.logout(language);
    } finally {
      clearSession();
    }
  }, [clearSession, preferences?.language]);

  const updateProfile = useCallback(
    async (payload) => {
      const language = normalizeLanguage(preferences?.language || 'fr');
      const data = await api.updateProfile(payload, language);
      applyPayload(data);
      return data;
    },
    [applyPayload, preferences?.language],
  );

  const updatePreferences = useCallback(
    async (payload) => {
      const language = normalizeLanguage(preferences?.language || 'fr');
      const data = await api.updatePreferences(payload, language);
      applyPayload(data);
      return data.preferences;
    },
    [applyPayload, preferences?.language],
  );

  const value = useMemo(
    () => ({
      user,
      preferences,
      loading,
      error,
      login,
      register,
      logout,
      refresh,
      updateProfile,
      updatePreferences,
    }),
    [user, preferences, loading, error, login, register, logout, refresh, updateProfile, updatePreferences],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
