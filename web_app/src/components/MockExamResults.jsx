import { Loader2, Send, Trophy } from 'lucide-react';

export default function MockExamResults({
  session,
  part2SavedCount,
  onSubmitForReview,
  submitting,
  submitted,
  error,
}) {
  if (!session) return null;

  return (
    <section className="space-y-4 rounded-3xl border border-emerald-500/20 bg-gradient-to-br from-slate-900 to-emerald-950/20 p-4">
      <div className="flex items-center gap-2">
        <Trophy className="h-5 w-5 text-emerald-300" />
        <h2 className="text-base font-semibold text-white">Пробник завершён</h2>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-2xl bg-slate-950/60 p-3">
          <p className="text-[11px] text-slate-500">1-я часть</p>
          <p className="text-lg font-bold text-violet-300">
            {session.part1_primary_score ?? 0}/{session.part1_primary_max ?? '—'} перв.
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Верно: {session.part1_correct ?? 0} из {session.part1_total ?? 0}
          </p>
        </div>
        <div className="rounded-2xl bg-slate-950/60 p-3">
          <p className="text-[11px] text-slate-500">2-я часть</p>
          <p className="text-lg font-bold text-amber-300">
            {part2SavedCount} реш.
          </p>
          <p className="mt-1 text-xs text-slate-400">отправлено на проверку после сдачи</p>
        </div>
      </div>

      {session.test_score != null && (
        <div className="rounded-2xl border border-blue-500/20 bg-blue-500/10 px-4 py-3 text-sm text-blue-200">
          Тестовый балл: <span className="font-bold text-white">{session.test_score}</span>
          /{session.test_score_max ?? 100}
        </div>
      )}

      {!submitted ? (
        <button
          type="button"
          onClick={onSubmitForReview}
          disabled={submitting}
          className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-emerald-600 to-teal-600 px-4 py-3 text-sm font-semibold text-white transition enabled:hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
          {submitting ? 'Отправляем репетитору...' : 'Сдать на проверку'}
        </button>
      ) : (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          Решения отправлены репетитору. Баллы за 2-ю часть появятся после проверки.
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
    </section>
  );
}
