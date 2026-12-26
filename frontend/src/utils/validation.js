const EMAIL_RE =
  /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;

export function isValidEmail(value) {
  if (typeof value !== 'string') return false;
  const email = value.trim();
  if (!email || email.length > 254) return false;
  if (/[\r\n\t]/.test(email)) return false;
  if (email.includes('..') || email.startsWith('.') || email.endsWith('.')) return false;
  if ((email.match(/@/g) || []).length !== 1) return false;
  const [local, domain] = email.split('@');
  if (!local || local.length > 64 || local.startsWith('.') || local.endsWith('.')) return false;
  if (domain.startsWith('.') || domain.endsWith('.') || domain.includes('..')) return false;
  return EMAIL_RE.test(email);
}

const WORKSPACE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;

export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;
export const NAME_MIN_LENGTH = 2;
export const NAME_MAX_LENGTH = 100;

export function isValidName(value) {
  if (typeof value !== 'string') return false;
  const name = value.trim();
  return name.length >= NAME_MIN_LENGTH && name.length <= NAME_MAX_LENGTH;
}

export function getPasswordChecks(value) {
  const password = String(value || '');
  return {
    length: password.length >= PASSWORD_MIN_LENGTH && password.length <= PASSWORD_MAX_LENGTH,
    upper: /[A-Z]/.test(password),
    lower: /[a-z]/.test(password),
    digit: /\d/.test(password),
    special: /[^A-Za-z0-9]/.test(password),
  };
}

export function isStrongPassword(value) {
  return Object.values(getPasswordChecks(value)).every(Boolean);
}

export function isValidWorkspace(value) {
  const text = String(value || '').trim();
  if (!text) return true;
  if (text.includes('..')) return false;
  return WORKSPACE_RE.test(text);
}

export function isValidGitHubPrUrl(value) {
  const text = String(value || '').trim();
  if (!text) return false;
  try {
    const parsed = new URL(text);
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'github.com') return false;
    const parts = parsed.pathname.split('/').filter(Boolean);
    return parts.length === 4 && parts[2] === 'pull' && /^\d+$/.test(parts[3]);
  } catch {
    return false;
  }
}
