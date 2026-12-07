import { useMemo } from 'react';
import { Award, BookCopy, Check, Hash, Layers } from 'lucide-react';
import MockExamModeToggle from './MockExamModeToggle';

const BOOK_YEARS = [2026, 2025];

function SegmentedControl({ options, value, onChange }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((option) => {
        const active = value === option.id;
        return (
          <button
            key={option.id}
            type="button"
            onClick={() => onChange(option.id)}
            className={`rounded-2xl px-3.5 py-2.5 text-xs font-semibold transition active:scale-[0.98] ${
              active
                ? 'bg-violet-600 text-white shadow-sm shadow-violet-900/20'
                : 'bg-slate-800/90 text-slate-300 hover:bg-slate-700 hover:text-white'
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

function SelectionGrid({
  items,
  selectedValue,
  onSelect,
  valueKey = 'value',
  assignedVariantNumber = null,
  solvedValues = null,
}) {
  if (!items.length) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-400">
        Нет данных для выбранного года. Запустите импорт сборника.
      </div>
    );
  }

  const solvedSet = solvedValues instanceof Set
    ? solvedValues
    : new Set(Array.isArray(solvedValues) ? solvedValues : []);

  return (
    <div className="grid grid-cols-4 gap-2.5 sm:grid-cols-5">
      {items.map((item) => {
        const value = item[valueKey];
        const active = selectedValue === value;
        const count = item.task_count ?? item.variant_count ?? 0;
        const isAssigned = assignedVariantNumber != null && value === assignedVariantNumber;
        const isSolved = solvedSet.has(value);
        const shortLabel = String(value);

        let stateClass =
          'border-white/10 bg-slate-900/80 text-slate-200 hover:border-zinc-500/50 hover:bg-slate-800 hover:text-white active:scale-[0.97]';
        if (active) {
          stateClass =
            'border-violet-400/50 bg-violet-600 text-white shadow-sm shadow-violet-900/25 ring-2 ring-violet-400/30';
        } else if (isAssigned) {
          stateClass =
            'border-amber-400/40 bg-amber-500/15 text-amber-50 hover:border-amber-300 hover:bg-amber-500/25 active:scale-[0.97]';
        } else if (isSolved) {
          stateClass =
            'border-emerald-500/35 bg-emerald-500/15 text-emerald-100 hover:border-emerald-400/60 hover:bg-emerald-500/25 active:scale-[0.97]';
        }

        return (
          <button
            key={`${item.book_year}-${value}`}
            type="button"
            onClick={() => onSelect(value)}
            aria-pressed={active}
            className={`relative flex min-h-[4.25rem] flex-col items-center justify-center gap-1 rounded-[1.15rem] border px-1.5 py-3 text-center transition-all duration-200 ${stateClass}`}
          >
            {isAssigned && (
              <span className="absolute -right-1 -top-1 rounded-full bg-amber-400 p-1 text-slate-950 shadow">
                <Award className="h-3 w-3" />
              </span>
            )}
            {isSolved && !active && (
              <span className="absolute -right-1 -top-1 rounded-full bg-emerald-500 p-1 text-white shadow">
                <Check className="h-3 w-3" strokeWidth={3} />
              </span>
            )}
            <span className={`text-lg font-bold tracking-tight ${active ? 'text-white' : ''}`}>
              {shortLabel}
            </span>
            <span className={`text-[10px] font-medium ${active ? 'text-white/80' : 'text-slate-400'}`}>
              {count} шт.
            </span>
          </button>
        );
      })}
    </div>
  );
}

export default function BookSelector({
  subject,
  viewMode,
  onViewModeChange,
  bookYear,
  onBookYearChange,
  variants,
  taskNumbers,
  selectedVariant,
  selectedTaskNumber,
  onVariantSelect,
  onTaskNumberSelect,
  loading,
  error,
  maxTaskNumber,
  isStudent,
  variantPracticeMode,
  onVariantPracticeModeChange,
  mockExamAssignment,
  assignedVariantNumber,
  solvedVariants = null,
  solvedTaskNumbers = null,
}) {
  const authorLabel = subject === 'physics' ? 'Демидова' : 'Ященко';

  const filteredVariants = useMemo(
    () => variants.filter((item) => item.book_year === bookYear),
    [variants, bookYear],
  );

  const filteredTaskNumbers = useMemo(
    () => taskNumbers.filter((item) => item.book_year === bookYear),
    [taskNumbers, bookYear],
  );

  const maxVariantNumber = useMemo(() => {
    if (!filteredVariants.length) {
      return subject === 'math' ? 36 : 30;
    }
    return Math.max(...filteredVariants.map((item) => item.variant_number));
  }, [filteredVariants, subject]);

  return (
    <section className="space-y-4 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
      <div className="flex items-center gap-2">
        <BookCopy className="h-4 w-4 text-violet-300" />
        <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">
          Сборник {authorLabel}
        </p>
      </div>

      <SegmentedControl
        options={[
          { id: 'variants', label: 'По вариантам' },
          { id: 'task_numbers', label: 'По номерам заданий' },
        ]}
        value={viewMode}
        onChange={onViewModeChange}
      />

      <div className="space-y-2">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Год сборника</p>
        <SegmentedControl
          options={BOOK_YEARS.map((year) => ({ id: year, label: String(year) }))}
          value={bookYear}
          onChange={onBookYearChange}
        />
      </div>

      {loading && (
        <div className="grid grid-cols-4 gap-2.5 sm:grid-cols-5">
          {Array.from({ length: 8 }).map((_, index) => (
            <div key={index} className="h-[4.25rem] animate-pulse rounded-[1.15rem] bg-slate-800/80" />
          ))}
        </div>
      )}

      {!loading && error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !error && viewMode === 'variants' && (
        <div className="space-y-2">
          <MockExamModeToggle
            value={variantPracticeMode}
            onChange={onVariantPracticeModeChange}
            disabled={!isStudent || !mockExamAssignment}
            assignmentNote={mockExamAssignment?.note}
          />
          {isStudent && !mockExamAssignment && assignedVariantNumber != null && (
            <p className="rounded-xl border border-slate-700 bg-slate-950/50 px-3 py-2 text-[11px] text-slate-400">
              Пробник назначен для варианта {assignedVariantNumber}. Выберите его, чтобы сдать работу на проверку.
            </p>
          )}
          {isStudent && assignedVariantNumber == null && (
            <p className="rounded-xl border border-slate-700 bg-slate-950/50 px-3 py-2 text-[11px] text-slate-400">
              Режим пробника доступен только для варианта, назначенного репетитором.
            </p>
          )}
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Layers className="h-3.5 w-3.5" />
            <span>Варианты 1–{maxVariantNumber} ({bookYear})</span>
          </div>
          <SelectionGrid
            items={filteredVariants}
            selectedValue={selectedVariant}
            onSelect={onVariantSelect}
            valueKey="variant_number"
            assignedVariantNumber={assignedVariantNumber}
            solvedValues={solvedVariants}
          />
        </div>
      )}

      {!loading && !error && viewMode === 'task_numbers' && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Hash className="h-3.5 w-3.5" />
            <span>Задания КИМ 1–{maxTaskNumber} ({bookYear})</span>
          </div>
          <SelectionGrid
            items={filteredTaskNumbers}
            selectedValue={selectedTaskNumber}
            onSelect={onTaskNumberSelect}
            valueKey="task_number"
            solvedValues={solvedTaskNumbers}
          />
          <div className="flex flex-wrap gap-3 pt-1 text-[10px] text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-violet-500" />
              Выбрано
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500/80" />
              Решено
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-slate-600" />
              Не решено
            </span>
          </div>
        </div>
      )}
    </section>
  );
}

export { BOOK_YEARS };
