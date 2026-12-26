export function formatDate(value, language = 'fr') {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  try {
    return new Intl.DateTimeFormat(language === 'ar' ? 'ar' : language, {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

export function formatDateShort(value, language = 'fr') {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  try {
    return new Intl.DateTimeFormat(language === 'ar' ? 'ar' : language, {
      dateStyle: 'medium',
    }).format(date);
  } catch {
    return date.toLocaleDateString();
  }
}

export function projectLabel(review) {
  if (!review) return '';
  if (review.project_name) return review.project_name;
  if (review.project && typeof review.project === 'object') {
    if (review.project.name) return review.project.name;
    if (review.project.repository) return review.project.repository;
  }
  return '';
}

export function truncateMiddle(value, max = 42) {
  const text = String(value || '');
  if (text.length <= max) return text;
  const head = Math.ceil((max - 1) / 2);
  const tail = Math.floor((max - 1) / 2);
  return `${text.slice(0, head)}…${text.slice(-tail)}`;
}

export function jsonPretty(value) {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
