import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookOpen,
  Loader2,
  Minus,
  Plus,
  Shuffle,
  Wrench,
} from 'lucide-react';
import { fetchBookTasks, submitTaskAnswer } from '../api/client';
import { isAuthError } from '../api/authState';
import { TaskCardSkeleton } from './LoadingSkeleton';
import TaskCard from './TaskCard';
import TaskPagination from './TaskPagination';
import { BOOK_AUTHOR_BY_SUBJECT } from '../utils/kim';
import {
  getTelegramIdFromLaunchParams,
  hapticForAnswerFeedback,
  hapticNotification,
} from '../utils/telegramWebApp';

const KIM_COUNTS = {
  math: 19,
  physics: 26,
};

const AUTHOR_LABELS = {
  math: 'Ященко',
  physics: 'Демидовой',
};

const SUBJECT_OPTIONS = [
  { id: 'math', label: 'Профильная математика' },
  { id: 'physics', label: 'Физика' },
];

function emptyCounts(subject) {
  const total = KIM_COUNTS[subject] ?? 19;
  const next = {};
  for (let i = 1; i <= total; i += 1) {
    next[i] = 0;
  }
  return next;
}

function shuffle(list) {
  const items = [...list];
  for (let i = items.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [items[i], items[j]] = [items[j], items[i]];
  }
  return items;
}

function getTaskKey(task) {
  return String(task?.id ?? '');
}

function QuantityStepper({ value, onChange, max = 8 }) {
  const dots = Math.min(Math.max(value, 0), 8);

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        aria-label="Уменьшить"
        disabled={value <= 0}
        onClick={() => onChange(Math.max(0, value - 1))}
        className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-white/10 bg-slate-900/80 text-violet-300 transition hover:border-violet-400/40 disabled:cursor-not-allowed disabled:opacity-35"
      >
        <Minus className="h-4 w-4" />
      </button>

      <div className="flex min-w-[5.5rem] items-center justify-center gap-1.5">
        {Array.from({ length: 5 }, (_, index) => (
          <span
            key={index}
            className={`h-2.5 w-2.5 rounded-full transition ${
              index < dots
                ? 'bg-violet-500 shadow-[0_0_8px_rgba(139,92,246,0.55)]'
                : 'bg-slate-700'
            }`}
          />
        ))}
        <span className="ml-1 min-w-[1.25rem] text-center text-sm font-semibold tabular-nums text-white">
          {value}
        </span>
      </div>

      <button
        type="button"
        aria-label="Увеличить"
        disabled={value >= max}
        onClick={() => onChange(Math.min(max, value + 1))}
        className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-white/10 bg-slate-900/80 text-violet-300 transition hover:border-violet-400/40 disabled:cursor-not-allowed disabled:opacity-35"
      >
        <Plus className="h-4 w-4" />
      </button>
    </div>
  );
}

export default function ConstructorTab({
  subject,
  onSubjectChange,
  tgUser,
  telegramId,
  onStatsRefresh,
}) {
  const [counts, setCounts] = useState(() => emptyCounts(subject));
  const [building, setBuilding] = useState(false);
  const [buildError, setBuildError] = useState(null);
  const [buildNotice, setBuildNotice] = useState(null);
  const [queue, setQueue] = useState([]);
  const [taskIndex, setTaskIndex] = useState(0);
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [showSolution, setShowSolution] = useState(false);
  const [taskResults, setTaskResults] = useState({});
  const [taskSession, setTaskSession] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);

  useEffect(() => {
    setCounts(emptyCounts(subject));
    setQueue([]);
    setTaskIndex(0);
    setAnswer('');
    setFeedback(null);
    setShowSolution(false);
    setTaskResults({});
    setTaskSession({});
    setBuildError(null);
    setBuildNotice(null);
  }, [subject]);

  const taskNumbers = useMemo(() => {
    const total = KIM_COUNTS[subject] ?? 19;
    return Array.from({ length: total }, (_, index) => index + 1);
  }, [subject]);

  const totalSelected = useMemo(
    () => Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0),
    [counts],
  );

  const authorLabel = AUTHOR_LABELS[subject] ?? 'сборников';
  const currentTask = queue[taskIndex] ?? null;

  const setCount = (taskNumber, value) => {
    setCounts((prev) => ({ ...prev, [taskNumber]: value }));
  };

  const restoreTaskState = useCallback((index, tasks, sessionMap) => {
    const task = tasks[index];
    if (!task) {
      setAnswer('');
      setFeedback(null);
      setShowSolution(false);
      setSubmitError(null);
      return;
    }
    const saved = sessionMap[getTaskKey(task)];
    setAnswer(saved?.answer ?? '');
    setFeedback(saved?.feedback ?? null);
    setShowSolution(Boolean(saved?.showSolution));
    setSubmitError(null);
  }, []);

  const handleTaskSelect = (index) => {
    setTaskIndex(index);
    restoreTaskState(index, queue, taskSession);
  };

  const handleAssemble = async () => {
    if (totalSelected <= 0 || building) return;

    setBuilding(true);
    setBuildError(null);
    setBuildNotice(null);

    try {
      const author = BOOK_AUTHOR_BY_SUBJECT[subject];
      const assembled = [];
      const usedIds = new Set();
      const shortages = [];

      for (const taskNumber of taskNumbers) {
        const need = Number(counts[taskNumber] || 0);
        if (need <= 0) continue;

        const response = await fetchBookTasks({
          subject,
          taskNumber,
          bookAuthor: author,
          limit: 100,
          offset: 0,
        });
        const pool = shuffle(
          (response?.items ?? []).filter((item) => !usedIds.has(String(item.id))),
        );
        const picked = pool.slice(0, need);
        picked.forEach((item) => usedIds.add(String(item.id)));
        assembled.push(...picked);

        if (picked.length < need) {
          shortages.push(`№${taskNumber}: ${picked.length}/${need}`);
        }
      }

      assembled.sort((a, b) => {
        const byNumber = (a.task_number ?? 0) - (b.task_number ?? 0);
        if (byNumber !== 0) return byNumber;
        return (a.variant_number ?? 0) - (b.variant_number ?? 0);
      });

      if (assembled.length === 0) {
        setBuildError(
          `Не удалось набрать задачи из сборников ${authorLabel}. Проверьте, что сборники импортированы.`,
        );
        setQueue([]);
        return;
      }

      setQueue(assembled);
      setTaskIndex(0);
      setTaskResults({});
      setTaskSession({});
      setAnswer('');
      setFeedback(null);
      setShowSolution(false);
      setBuildNotice(
        shortages.length
          ? `Собрано ${assembled.length} задач. Не хватило: ${shortages.join(', ')}.`
          : `Собрано ${assembled.length} задач из сборников ${authorLabel}.`,
      );
      hapticNotification('success');
    } catch (error) {
      if (!isAuthError(error)) {
        setBuildError(error.message || 'Не удалось собрать вариант');
      }
    } finally {
      setBuilding(false);
    }
  };

  const handleSubmit = async () => {
    if (!currentTask || !answer.trim() || submitting) return;

    const taskKey = getTaskKey(currentTask);
    const trimmed = answer.trim();
    setSubmitting(true);
    setSubmitError(null);

    try {
      const result = await submitTaskAnswer(currentTask.id, {
        answer: trimmed,
        telegram_id: telegramId ?? tgUser?.id ?? getTelegramIdFromLaunchParams(),
        username: tgUser?.username ?? null,
        first_name: tgUser?.first_name ?? null,
        last_name: tgUser?.last_name ?? null,
        practice_mode: 'drill',
      });

      const nextFeedback = result.feedback;
      const resultKey = nextFeedback === 'no_reference' ? 'saved' : nextFeedback;

      setFeedback(nextFeedback);
      setTaskResults((prev) => ({ ...prev, [taskKey]: resultKey }));
      setTaskSession((prev) => ({
        ...prev,
        [taskKey]: {
          answer: trimmed,
          feedback: nextFeedback,
          showSolution,
        },
      }));

      if (result.is_correct === true || result.is_correct === false) {
        onStatsRefresh?.();
      }
      hapticForAnswerFeedback(nextFeedback);

      if (nextFeedback === 'correct' && taskIndex < queue.length - 1) {
        window.setTimeout(() => {
          const nextIndex = taskIndex + 1;
          setTaskIndex(nextIndex);
          restoreTaskState(nextIndex, queue, {
            ...taskSession,
            [taskKey]: {
              answer: trimmed,
              feedback: nextFeedback,
              showSolution,
            },
          });
        }, 900);
      }
    } catch (error) {
      if (!isAuthError(error)) {
        setSubmitError(error.message || 'Не удалось проверить ответ');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const topicName = currentTask
    ? `${currentTask.book_author === 'demidova' ? 'Демидова' : 'Ященко'} ${currentTask.book_year} · вар. ${currentTask.variant_number} · №${currentTask.task_number}`
    : null;

  const paginationResults = queue.map((item) => taskResults[getTaskKey(item)] ?? null);

  return (
    <div className="space-y-4 px-4 pb-28">
      <section className="rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <div className="flex items-center gap-2">
          <Wrench className="h-5 w-5 text-violet-300" />
          <div>
            <h2 className="text-base font-semibold text-white">Конструктор варианта</h2>
            <p className="mt-1 text-sm text-slate-400">
              Укажите, сколько задач каждого номера взять из сборников {authorLabel}.
            </p>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {SUBJECT_OPTIONS.map((option) => {
            const active = subject === option.id;
            return (
              <button
                key={option.id}
                type="button"
                onClick={() => onSubjectChange?.(option.id)}
                className={`rounded-full px-3 py-2 text-xs font-medium transition ${
                  active
                    ? 'bg-violet-600 text-white'
                    : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                }`}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </section>

      <section className="space-y-2 rounded-3xl border border-white/5 bg-slate-900/60 p-3">
        {taskNumbers.map((taskNumber) => (
          <div
            key={taskNumber}
            className="flex items-center justify-between gap-3 rounded-2xl border border-white/5 bg-slate-950/40 px-3 py-2.5"
          >
            <div className="min-w-0">
              <p className="text-sm font-semibold text-white">Задание №{taskNumber}</p>
              <p className="text-[11px] text-slate-500">
                Из сборников {authorLabel}
              </p>
            </div>
            <QuantityStepper
              value={counts[taskNumber] ?? 0}
              onChange={(value) => setCount(taskNumber, value)}
            />
          </div>
        ))}
      </section>

      <div className="rounded-2xl border border-violet-500/25 bg-violet-500/10 px-4 py-3 text-sm font-medium text-violet-800">
        Выбрано задач: <span className="font-bold text-violet-950">{totalSelected}</span>
      </div>

      {buildError && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {buildError}
        </div>
      )}
      {buildNotice && (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100">
          {buildNotice}
        </div>
      )}

      <button
        type="button"
        disabled={totalSelected === 0 || building}
        onClick={handleAssemble}
        className="btn-brand disabled:cursor-not-allowed disabled:opacity-40"
      >
        {building ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <Shuffle className="h-4 w-4" />
        )}
        {building ? 'Собираем вариант…' : 'Собрать вариант'}
      </button>

      {queue.length > 0 && (
        <section className="space-y-4 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-violet-300" />
            <div>
              <h3 className="text-sm font-semibold text-white">Собранный вариант</h3>
              <p className="text-xs text-slate-400">
                {queue.length} задач · можно сразу прорешивать ниже
              </p>
            </div>
          </div>

          <TaskPagination
            count={queue.length}
            currentIndex={taskIndex}
            results={paginationResults}
            onSelect={handleTaskSelect}
          />

          {currentTask ? (
            <TaskCard
              task={currentTask}
              topicName={topicName}
              taskIndex={taskIndex}
              taskCount={queue.length}
              answer={answer}
              onAnswerChange={setAnswer}
              feedback={feedback}
              showSolution={showSolution}
              onToggleSolution={() => {
                setShowSolution((prev) => {
                  const next = !prev;
                  const key = getTaskKey(currentTask);
                  setTaskSession((session) => ({
                    ...session,
                    [key]: {
                      ...(session[key] || {}),
                      answer,
                      feedback,
                      showSolution: next,
                    },
                  }));
                  return next;
                });
              }}
              onSubmit={handleSubmit}
              submitting={submitting}
              submitError={submitError}
            />
          ) : (
            <TaskCardSkeleton />
          )}
        </section>
      )}
    </div>
  );
}
