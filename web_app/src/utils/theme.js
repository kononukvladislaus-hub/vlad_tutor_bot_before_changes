/** Theme: dark (default) | light. Persisted in localStorage. */
const STORAGE_KEY = 'tutor-webapp-theme';

export function getStoredTheme() {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    if (value === 'light' || value === 'dark') {
      return value;
    }
  } catch {
    /* ignore */
  }
  return 'dark';
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  const root = document.documentElement;
  root.setAttribute('data-theme', next);
  root.style.colorScheme = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* ignore */
  }

  try {
    const tg = window.Telegram?.WebApp;
    if (tg) {
      const header = next === 'light' ? '#ffffff' : '#121216';
      const bg = next === 'light' ? '#ffffff' : '#151518';
      tg.setHeaderColor?.(header);
      tg.setBackgroundColor?.(bg);
    }
  } catch {
    /* ignore */
  }

  return next;
}

export function toggleTheme(current) {
  return applyTheme(current === 'light' ? 'dark' : 'light');
}
