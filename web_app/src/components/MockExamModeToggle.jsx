import { Award, BookOpenCheck } from 'lucide-react';

export default function MockExamModeToggle({ value, onChange, disabled, assignmentNote }) {
  if (disabled) {
    return null;
  }

  return (
    <section className="space-y-2 rounded-2xl border border-amber-500/20 bg-amber-500/5 p-3">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-amber-200">
        <Award className="h-3.5 w-3.5" />
        Режим варианта
      </div>
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={() => onChange('drill')}
          className={`rounded-xl px-3 py-2 text-xs font-medium transition ${
            value === 'drill'
              ? 'bg-violet-600 text-white'
              : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
          }`}
        >
          Нарешка
        </button>
        <button
          type="button"
          onClick={() => onChange('mock_exam')}
          className={`flex items-center justify-center gap-1 rounded-xl px-3 py-2 text-xs font-medium transition ${
            value === 'mock_exam'
              ? 'bg-amber-500 text-slate-950'
              : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
          }`}
        >
          <BookOpenCheck className="h-3.5 w-3.5" />
          Сдать как пробник
        </button>
      </div>
      {value === 'mock_exam' && (
        <p className="text-[11px] leading-relaxed text-amber-100/80">
          1-я часть проверяется автоматически. Решения 2-й части отправятся репетитору на проверку.
        </p>
      )}
      {assignmentNote && (
        <p className="text-[11px] leading-relaxed text-slate-400">
          Комментарий репетитора: {assignmentNote}
        </p>
      )}
    </section>
  );
}
