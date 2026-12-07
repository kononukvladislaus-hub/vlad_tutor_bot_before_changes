const DEFAULT_COLORS = {
  headerColor: '#0f1018',
  backgroundColor: '#0f1018',
};

const STUB_WEB_APP = Object.freeze({
  initData: '',
  initDataUnsafe: {},
  ready: () => {},
  expand: () => {},
  close: () => {},
  setHeaderColor: () => {},
  setBackgroundColor: () => {},
  enableClosingConfirmation: () => {},
  HapticFeedback: Object.freeze({
    impactOccurred: () => {},
    notificationOccurred: () => {},
    selectionChanged: () => {},
  }),
});

/** Первичный wait: ~10 попыток с интервалом 300мс (SDK на телефоне гидратится асинхронно). */
const INIT_DATA_WAIT_MS = 3000;
const INIT_DATA_POLL_MS = 300;
/** Фоновый watch после «Гость»: SDK иногда отдаёт initData ещё позже. */
const INIT_DATA_WATCH_MS = 15000;

/**
 * initData из hash запуска Telegram (#tgWebAppData=...), пока SDK ещё не готов.
 */
function getInitDataFromLocationHash() {
  if (typeof window === 'undefined') {
    return '';
  }

  try {
    const hash = window.location.hash.startsWith('#')
      ? window.location.hash.slice(1)
      : window.location.hash;
    if (!hash) {
      return '';
    }
    const params = new URLSearchParams(hash);
    const fromHash = params.get('tgWebAppData');
    if (fromHash && fromHash.trim()) {
      return fromHash.trim();
    }
  } catch (error) {
    console.warn('Failed to read tgWebAppData from hash', error);
  }

  return '';
}

/**
 * Находимся ли мы внутри Telegram WebApp (телефон / клиент), а не в обычном браузере.
 * В этом случае нельзя падать в VITE_DEV_TELEGRAM_ID / dev_user.
 */
export function isTelegramWebAppEnvironment() {
  if (typeof window === 'undefined') {
    return false;
  }

  if (window.Telegram?.WebApp) {
    return true;
  }

  if (getInitDataFromLocationHash()) {
    return true;
  }

  // Telegram mobile WebView UA обычно содержит Telegram (Desktop уже блокируется в index.html).
  const ua = navigator.userAgent || '';
  if (/Telegram/i.test(ua) && !/TelegramDesktop/i.test(ua)) {
    return true;
  }

  return false;
}

/**
 * Safe Telegram WebApp accessor.
 * On desktop Telegram may inject WebApp without usable initData; calling
 * expand/setHeaderColor there can crash WebView — return a no-op stub instead.
 */
export const getTelegramWebApp = () => {
  if (typeof window !== 'undefined' && window.Telegram?.WebApp?.initData) {
    return window.Telegram.WebApp;
  }
  return {
    initData: '',
    initDataUnsafe: {},
    ready: () => {},
    expand: () => {},
    close: () => {},
    setHeaderColor: () => {},
    setBackgroundColor: () => {},
    enableClosingConfirmation: () => {},
    HapticFeedback: {
      impactOccurred: () => {},
      notificationOccurred: () => {},
      selectionChanged: () => {},
    },
  };
};

function callTelegramMethod(webApp, methodName, ...args) {
  const method = webApp?.[methodName];
  if (typeof method !== 'function') {
    return false;
  }

  try {
    method.apply(webApp, args);
    return true;
  } catch (error) {
    console.warn(`Telegram WebApp.${methodName} failed`, error);
    return false;
  }
}

/**
 * Актуальный initData прямо из Telegram WebApp (не из stub).
 * Вызывать перед каждым API-запросом.
 */
export function getTelegramInitData() {
  if (typeof window === 'undefined') {
    return '';
  }

  try {
    // Только нативный объект — никогда не через getTelegramWebApp() stub.
    const webApp = window.Telegram && window.Telegram.WebApp;
    if (webApp) {
      const live = webApp.initData;
      if (typeof live === 'string' && live.length > 0) {
        const trimmed = live.trim();
        if (trimmed) {
          return trimmed;
        }
      }
    }
  } catch (error) {
    console.warn('Failed to read window.Telegram.WebApp.initData', error);
  }

  // Fallback: данные запуска из hash, пока SDK ещё инициализируется.
  return getInitDataFromLocationHash();
}

/**
 * Есть ли на странице нативный Telegram.WebApp (мобильный клиент / WebView).
 */
export function hasNativeTelegramWebApp() {
  try {
    return Boolean(typeof window !== 'undefined' && window.Telegram && window.Telegram.WebApp);
  } catch {
    return false;
  }
}

export function hasTelegramInitData() {
  return Boolean(getTelegramInitData());
}

/**
 * Telegram ID из URL бота (?tgId=) или start_param, когда initData пуст.
 */
export function getTelegramIdFromLaunchParams() {
  if (typeof window === 'undefined') {
    return null;
  }

  const parseId = (raw) => {
    if (raw == null || raw === '') return null;
    const text = String(raw).trim();
    // start_param вида "tgId_123" / "u123" / просто число
    const matched = text.match(/(?:^|[^\d])(\d{5,})$/) || text.match(/^(\d{5,})$/);
    const candidate = matched ? matched[1] : text;
    const value = Number(candidate);
    return Number.isFinite(value) && value > 0 ? value : null;
  };

  try {
    const search = new URLSearchParams(window.location.search || '');
    for (const key of ['tgId', 'tg_id', 'telegram_id', 'telegramId']) {
      const fromQuery = parseId(search.get(key));
      if (fromQuery) {
        return fromQuery;
      }
    }

    // Telegram также кладёт start_param в hash / initDataUnsafe.
    const hash = window.location.hash.startsWith('#')
      ? window.location.hash.slice(1)
      : window.location.hash;
    if (hash) {
      const hashParams = new URLSearchParams(hash);
      const fromStartParam = parseId(
        hashParams.get('tgWebAppStartParam') || hashParams.get('tgId'),
      );
      if (fromStartParam) {
        return fromStartParam;
      }
    }

    const startParam = window.Telegram?.WebApp?.initDataUnsafe?.start_param;
    const fromUnsafe = parseId(startParam);
    if (fromUnsafe) {
      return fromUnsafe;
    }
  } catch (error) {
    console.warn('[TG] failed to read tgId from launch params', error);
  }

  return null;
}

/**
 * Пользователь для UI: сначала initData, иначе tgId из URL бота.
 */
export function resolveTelegramUserForUi() {
  const fromInit = getTelegramUnsafeUser();
  if (fromInit?.id) {
    return fromInit;
  }

  const urlId = getTelegramIdFromLaunchParams();
  if (!urlId) {
    return null;
  }

  return {
    id: urlId,
    username: null,
    first_name: null,
    last_name: null,
    photo_url: null,
    __fromUrlTgId: true,
  };
}

/**
 * Ждём появления реального initData (SDK async / поздняя гидратация WebView).
 * Несколько попыток с интервалом 200–500мс — на телефоне данные часто приходят с задержкой.
 * Не резолвится в stub — только пустая строка по таймауту.
 */
export function waitForTelegramInitData(
  timeoutMs = INIT_DATA_WAIT_MS,
  intervalMs = INIT_DATA_POLL_MS,
) {
  const existing = getTelegramInitData();
  if (existing) {
    return Promise.resolve(existing);
  }

  // Вне Telegram не ждём зря.
  if (!isTelegramWebAppEnvironment()) {
    return Promise.resolve('');
  }

  const pollEvery = Math.min(500, Math.max(200, intervalMs || INIT_DATA_POLL_MS));

  return new Promise((resolve) => {
    const started = Date.now();
    let settled = false;
    let attempt = 0;

    const finish = (value) => {
      if (settled) return;
      settled = true;
      window.clearInterval(timerId);
      window.removeEventListener('telegram-webapp-ready', onReady);
      if (value) {
        console.log(`[TG] initData ready after ${attempt} attempt(s), len=${value.length}`);
      } else {
        console.warn(`[TG] initData still empty after ${attempt} attempt(s) / ${timeoutMs}ms`);
      }
      resolve(value || '');
    };

    const tick = () => {
      attempt += 1;
      const value = getTelegramInitData();
      if (value) {
        finish(value);
        return;
      }
      console.log(`[TG] initData poll #${attempt}: empty`);
      if (Date.now() - started >= timeoutMs) {
        finish('');
      }
    };

    const onReady = () => tick();
    window.addEventListener('telegram-webapp-ready', onReady);
    const timerId = window.setInterval(tick, pollEvery);
    tick();
  });
}

/**
 * Фоновый watcher: как только initData появится позже старта — один раз вызывает onReady.
 * @returns {() => void} unsubscribe
 */
export function watchTelegramInitData(
  onReady,
  { intervalMs = INIT_DATA_POLL_MS, timeoutMs = INIT_DATA_WATCH_MS } = {},
) {
  if (typeof onReady !== 'function' || typeof window === 'undefined') {
    return () => {};
  }

  const existing = getTelegramInitData();
  if (existing) {
    onReady(existing);
    return () => {};
  }

  if (!isTelegramWebAppEnvironment()) {
    return () => {};
  }

  const pollEvery = Math.min(500, Math.max(200, intervalMs || INIT_DATA_POLL_MS));
  const started = Date.now();
  let settled = false;
  let attempt = 0;

  const stop = () => {
    settled = true;
    window.clearInterval(timerId);
    window.removeEventListener('telegram-webapp-ready', onEvent);
  };

  const tick = () => {
    if (settled) return;
    attempt += 1;
    const value = getTelegramInitData();
    if (value) {
      console.log(`[TG] late initData via watch #${attempt}, len=${value.length}`);
      stop();
      onReady(value);
      return;
    }
    if (Date.now() - started >= timeoutMs) {
      console.warn(`[TG] watch timed out after ${attempt} polls — initData так и не появился`);
      stop();
    }
  };

  const onEvent = () => tick();
  window.addEventListener('telegram-webapp-ready', onEvent);
  const timerId = window.setInterval(tick, pollEvery);
  tick();

  return stop;
}

function parseUserFromInitData(initData) {
  if (!initData) {
    return null;
  }
  try {
    const params = new URLSearchParams(initData);
    const rawUser = params.get('user');
    if (!rawUser) {
      return null;
    }
    return JSON.parse(rawUser);
  } catch (error) {
    console.warn('Failed to parse user from initData', error);
    return null;
  }
}

export function getTelegramUnsafeUser() {
  if (typeof window === 'undefined') {
    return null;
  }

  const webApp = window.Telegram?.WebApp;
  if (webApp?.initData && webApp.initDataUnsafe?.user) {
    return webApp.initDataUnsafe.user;
  }

  return parseUserFromInitData(getTelegramInitData());
}

export function initTelegramWebApp(options = {}) {
  const native = typeof window !== 'undefined' ? window.Telegram?.WebApp : null;
  const webApp = native?.initData ? native : getTelegramWebApp();
  if (!webApp.initData) {
    return webApp;
  }

  const {
    headerColor = DEFAULT_COLORS.headerColor,
    backgroundColor = DEFAULT_COLORS.backgroundColor,
    expand = true,
  } = options;

  callTelegramMethod(webApp, 'ready');
  if (expand) {
    callTelegramMethod(webApp, 'expand');
  }
  callTelegramMethod(webApp, 'setHeaderColor', headerColor);
  callTelegramMethod(webApp, 'setBackgroundColor', backgroundColor);

  return webApp;
}

export function hapticImpact(style = 'light') {
  try {
    const native = window.Telegram?.WebApp;
    native?.HapticFeedback?.impactOccurred?.(style);
  } catch (error) {
    console.warn('Telegram haptic impact failed', error);
  }
}

export function hapticNotification(type = 'warning') {
  try {
    const native = window.Telegram?.WebApp;
    native?.HapticFeedback?.notificationOccurred?.(type);
  } catch (error) {
    console.warn('Telegram haptic notification failed', error);
  }
}

export function hapticForAnswerFeedback(feedback) {
  if (feedback === 'correct') {
    hapticImpact('light');
    return;
  }
  if (feedback === 'incorrect') {
    hapticImpact('medium');
    return;
  }
  hapticNotification('warning');
}

export { STUB_WEB_APP };
