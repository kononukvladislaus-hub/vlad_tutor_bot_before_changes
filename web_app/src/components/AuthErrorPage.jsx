import { ShieldAlert } from 'lucide-react';
import { resetAuthBlocked } from '../api/authState';

export default function AuthErrorPage({ detail = null }) {
  const handleRetry = () => {
    resetAuthBlocked();
    window.location.reload();
  };

  return (
    <div className="app-shell flex min-h-screen items-center justify-center px-6 text-center">
      <div className="max-w-sm space-y-4">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-rose-500/30 bg-rose-500/10">
          <ShieldAlert className="h-7 w-7 text-rose-300" />
        </div>
        <div className="space-y-2">
          <h1 className="text-xl font-semibold">Ошибка авторизации</h1>
          <p className="text-sm text-slate-400">
            Не удалось подтвердить ваш сеанс в Telegram. Откройте приложение заново из бота.
          </p>
          {detail ? (
            <p className="text-xs text-rose-300/80">{detail}</p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={handleRetry}
          className="w-full rounded-2xl bg-gradient-to-r from-rose-600 to-orange-600 px-4 py-3 text-sm font-semibold text-white"
        >
          Попробовать снова
        </button>
      </div>
    </div>
  );
}
