const STATUS_STYLES = {
  correct: 'border-emerald-400/50 bg-emerald-500/20 text-emerald-100 shadow-sm shadow-emerald-900/20',
  incorrect: 'border-rose-400/50 bg-rose-500/20 text-rose-100 shadow-sm shadow-rose-900/20',
  saved: 'border-sky-400/50 bg-sky-500/20 text-sky-100 shadow-sm shadow-sky-900/20',
};

export default function TaskPagination({
  count,
  currentIndex,
  results = [],
  onSelect,
}) {
  if (count <= 1) {
    return null;
  }

  return (
    <div className="rounded-3xl border border-white/5 bg-slate-900/60 px-3 py-3.5">
      <div className="mb-2.5 flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Задачи
        </p>
        <p className="text-[11px] tabular-nums text-slate-500">
          {currentIndex + 1} / {count}
        </p>
      </div>

      <div className="flex gap-2 overflow-x-auto pb-1 [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {Array.from({ length: count }, (_, index) => {
          const status = results[index] ?? null;
          const isActive = index === currentIndex;

          let className =
            'border-white/10 bg-slate-800/90 text-slate-300 hover:border-zinc-500/60 hover:bg-slate-700 hover:text-white active:scale-95';
          if (isActive) {
            className =
              'border-violet-400/50 bg-violet-600 text-white shadow-sm shadow-violet-900/25 ring-2 ring-violet-400/30';
          } else if (status && STATUS_STYLES[status]) {
            className = `${STATUS_STYLES[status]} hover:brightness-110 active:scale-95`;
          }

          return (
            <button
              key={index}
              type="button"
              aria-label={`Задача ${index + 1}`}
              aria-current={isActive ? 'true' : undefined}
              onClick={() => onSelect(index)}
              className={`flex h-11 min-w-11 shrink-0 items-center justify-center rounded-2xl border text-sm font-bold tabular-nums transition-all duration-200 ${className}`}
            >
              {index + 1}
            </button>
          );
        })}
      </div>
    </div>
  );
}
