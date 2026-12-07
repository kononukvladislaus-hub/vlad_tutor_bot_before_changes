import { useEffect, useState } from 'react';

export class AuthError extends Error {
  constructor(message = 'Ошибка авторизации', detail = null) {
    super(message);
    this.name = 'AuthError';
    this.detail = detail;
    this.isAuthError = true;
  }
}

let authBlocked = false;
let authErrorDetail = null;
const listeners = new Set();

function notifyListeners() {
  const snapshot = { blocked: authBlocked, detail: authErrorDetail };
  listeners.forEach((listener) => {
    try {
      listener(snapshot);
    } catch (error) {
      console.warn('[Auth] listener failed', error);
    }
  });
}

export function isAuthBlocked() {
  return authBlocked;
}

export function getAuthErrorDetail() {
  return authErrorDetail;
}

export function isAuthError(error) {
  return Boolean(
    error?.isAuthError
    || error?.name === 'AuthError'
    || error?.response?.status === 401,
  );
}

export function markAuthBlocked(detail = null) {
  if (authBlocked) {
    return;
  }

  authBlocked = true;
  authErrorDetail = detail;
  console.error('[Auth] API returned 401 Unauthorized:', detail ?? 'Unauthorized');
  notifyListeners();
}

export function resetAuthBlocked() {
  authBlocked = false;
  authErrorDetail = null;
  notifyListeners();
}

export function subscribeToAuthBlocked(listener) {
  listeners.add(listener);
  listener({ blocked: authBlocked, detail: authErrorDetail });
  return () => {
    listeners.delete(listener);
  };
}

export function useAuthBlocked() {
  const [state, setState] = useState(() => ({
    blocked: authBlocked,
    detail: authErrorDetail,
  }));

  useEffect(() => subscribeToAuthBlocked(setState), []);

  return state;
}
