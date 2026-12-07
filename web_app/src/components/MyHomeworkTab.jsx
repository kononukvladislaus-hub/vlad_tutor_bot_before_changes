import { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  BookOpenCheck,
  CalendarClock,
  CheckCircle2,
  Clock3,
  Loader2,
  Play,
} from 'lucide-react';
import { fetchStudentAssignments } from '../api/client';
import { isAuthError } from '../api/authState';

const SUBJECT_LABELS = {
  math: 'Математика',
  physics: 'Физика',
};

const STATUS_STYLES = {
  assigned: 'bg-amber-500/15 text-amber-300',
  in_progress: 'bg-sky-500/15 text-sky-300',
  submitted: 'bg-emerald-500/15 text-emerald-300',
  completed: 'bg-violet-500/15 text-violet-300',
};

function formatDeadline(deadline) {
  if (!deadline) return null;
  return new Date(deadline).toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function AssignmentCard({ item, onOpenHomework, onOpenMockExam }) {
  const isHomework = item.assignment_type === 'homework';
  const progress = item.progress || { answered: 0, total: 0, correct: 0 };
  const deadlineLabel = formatDeadline(item.deadline);

  const handleOpen = () => {
    if (isHomework && item.work_assignment_id) {
      onOpenHomework?.(item.work_assignment_id);
      return;
    }
    onOpenMockExam?.(item);
  };

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{item.title}</p>
          <p className="mt-1 text-xs text-slate-400">
            {SUBJECT_LABELS[item.subject] || item.subject}
            {isHomework ? ' · ДЗ' : ' · Пробник'}
          </p>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
            STATUS_STYLES[item.status] || 'bg-slate-700 text-slate-300'
          }`}
        >
          {item.status_label || item.status}
        </span>
      </div>

      {isHomework && progress.total > 0 && (
        <p className="mb-2 text-xs text-slate-500">
          Решено: {progress.answered}/{progress.total}
          {progress.correct > 0 ? ` · верно ${progress.correct}` : ''}
        </p>
      )}

      {!isHomework && item.label && (
        <p className="mb-2 text-xs text-slate-400">{item.label}</p>
      )}

      {deadlineLabel && (
        <p className="mb-2 flex items-center gap-1.5 text-xs text-amber-300">
          <CalendarClock className="h-3.5 w-3.5" />
          Дедлайн: {deadlineLabel}
        </p>
      )}

      {item.note && (
        <p className="mb-3 rounded-xl bg-slate-950/60 px-3 py-2 text-xs text-slate-400">
          {item.note}
        </p>
      )}

      <button
        type="button"
        onClick={handleOpen}
        disabled={!item.can_open}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-600 to-indigo-600 px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"
      >
        {item.status === 'submitted' || item.status === 'completed' ? (
          <>
            <CheckCircle2 className="h-4 w-4" />
            Открыть
          </>
        ) : (
          <>
            <Play className="h-4 w-4" />
            {isHomework ? 'Решить' : 'Открыть пробник'}
          </>
        )}
      </button>
    </article>
  );
}

export default function MyHomeworkTab({
  telegramId,
  onOpenHomework,
  onOpenMockExam,
  refreshToken = 0,
}) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!telegramId) return undefined;

    let cancelled = false;

    async function loadItems() {
      setLoading(true);
      setError(null);
      try {
        const data = await fetchStudentAssignments(telegramId, { includeCompleted: true });
        if (cancelled) return;
        setItems(data);
      } catch (err) {
        if (cancelled || isAuthError(err)) return;
        setError(err.message || 'Не удалось загрузить задания');
        setItems([]);
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadItems();
    return () => {
      cancelled = true;
    };
  }, [telegramId, refreshToken]);

  return (
    <div className="space-y-4 px-4 pb-28">
      <section className="rounded-3xl border border-sky-500/20 bg-gradient-to-br from-slate-900 to-sky-950/20 p-4">
        <div className="flex items-center gap-2">
          <BookOpenCheck className="h-5 w-5 text-sky-300" />
          <h2 className="text-base font-semibold text-white">Мои ДЗ</h2>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          Назначенные домашние задания и пробники от преподавателя.
        </p>
      </section>

      {loading && (
        <div className="flex min-h-[20vh] items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-sky-400" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !error && !items.length && (
        <div className="rounded-3xl border border-dashed border-slate-700 p-8 text-center text-sm text-slate-500">
          <Clock3 className="mx-auto mb-3 h-8 w-8 text-slate-600" />
          Пока нет назначенных работ.
        </div>
      )}

      <div className="space-y-3">
        {items.map((item) => (
          <AssignmentCard
            key={
              item.work_assignment_id
                ? `work-${item.work_assignment_id}`
                : `mock-${item.mock_exam_assignment_id}`
            }
            item={item}
            onOpenHomework={onOpenHomework}
            onOpenMockExam={onOpenMockExam}
          />
        ))}
      </div>
    </div>
  );
}

export function HomeworkSolver({
  assignment,
  telegramId,
  tgUser,
  onBack,
  onSubmitted,
}) {
  const [taskIndex, setTaskIndex] = useState(0);
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [showSolution, setShowSolution] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [taskResults, setTaskResults] = useState({});
  const [finishing, setFinishing] = useState(false);
  const [finishError, setFinishError] = useState(null);
  const advanceTimerRef = useRef(null);

  const tasks = assignment?.tasks || [];
  const currentTask = tasks[taskIndex] || null;
  const progress = assignment?.progress || { answered: 0, total: tasks.length, correct: 0 };
  const canSubmitHomework = assignment?.can_submit && progress.answered >= progress.total;

  useEffect(() => {
    setAnswer('');
    setFeedback(null);
    setShowSolution(false);
    setSubmitError(null);

    const taskKey = String(currentTask?.id ?? '');
    if (!taskKey) return;

    const saved = taskResults[taskKey];
    if (saved?.userAnswer) {
      setAnswer(saved.userAnswer);
      setFeedback(saved.feedback ?? null);
    }
    // Only react to task switch — not every taskResults object identity change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentTask?.id]);

  useEffect(() => () => {
    if (advanceTimerRef.current) {
      window.clearTimeout(advanceTimerRef.current);
    }
  }, []);

  const applyResult = (taskKey, userAnswer, result) => {
    setTaskResults((prev) => ({
      ...prev,
      [taskKey]: {
        userAnswer,
        feedback: result.feedback,
        is_correct: result.is_correct,
      },
    }));
    setFeedback(result.feedback);
  };

  const handleSubmitAnswer = async () => {
    if (!currentTask || !answer.trim() || submitting) return;

    setSubmitting(true);
    setSubmitError(null);
    try {
      const { submitPracticeTaskAnswer } = await import('../api/client');
      const result = await submitPracticeTaskAnswer(currentTask.id, {
        answer: answer.trim(),
        telegram_id: telegramId,
        username: tgUser?.username ?? null,
        first_name: tgUser?.first_name ?? null,
        last_name: tgUser?.last_name ?? null,
        session_id: assignment.session_id ?? null,
        work_assignment_id: assignment.work_assignment_id,
        practice_mode: 'drill',
      });
      applyResult(String(currentTask.id), answer.trim(), result);
      try {
        const { fetchStudentAssignmentDetail } = await import('../api/client');
        const refreshed = await fetchStudentAssignmentDetail(
          telegramId,
          assignment.work_assignment_id,
        );
        onSubmitted?.(refreshed);
      } catch {
        // ignore refresh errors after answer submit
      }
      if (result.feedback === 'correct' && taskIndex < tasks.length - 1) {
        if (advanceTimerRef.current) {
          window.clearTimeout(advanceTimerRef.current);
        }
        advanceTimerRef.current = window.setTimeout(
          () => setTaskIndex((value) => value + 1),
          900,
        );
      }
    } catch (err) {
      setSubmitError(err.message || 'Не удалось проверить ответ');
    } finally {
      setSubmitting(false);
    }
  };

  const handleFinishHomework = async () => {
    setFinishing(true);
    setFinishError(null);
    try {
      const { submitHomeworkAssignment } = await import('../api/client');
      const updated = await submitHomeworkAssignment(assignment.work_assignment_id);
      onSubmitted?.(updated);
    } catch (err) {
      setFinishError(err.message || 'Не удалось сдать домашнее задание');
    } finally {
      setFinishing(false);
    }
  };

  if (!assignment) {
    return null;
  }

  return (
    <div className="space-y-4 px-4 pb-28">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
      >
        <ArrowLeft className="h-4 w-4" />
        К списку ДЗ
      </button>

      <section className="rounded-2xl border border-sky-500/20 bg-slate-900/70 p-4">
        <h3 className="text-base font-semibold text-white">{assignment.title}</h3>
        <p className="mt-1 text-xs text-slate-400">
          {SUBJECT_LABELS[assignment.subject] || assignment.subject}
          {' · '}
          {progress.answered}/{progress.total} задач
        </p>
      </section>

      {currentTask ? (
        <>
          {currentTask.image_url && (
            <div className="overflow-hidden rounded-2xl border border-white/5 bg-slate-900/70">
              <img
                src={currentTask.image_url}
                alt="Условие задачи"
                className="max-h-80 w-full object-contain"
              />
            </div>
          )}

          <div className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <span className="text-xs text-slate-500">
                Задача {taskIndex + 1} / {tasks.length}
              </span>
              <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] text-violet-300">
                {currentTask.topic}
              </span>
            </div>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
              {currentTask.text}
            </p>
          </div>

          <div className="space-y-2">
            <label htmlFor="homework-answer" className="text-sm text-slate-400">
              Ваш ответ
            </label>
            <input
              id="homework-answer"
              type="text"
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="Введите ответ..."
              className="form-control"
            />
          </div>

          <button
            type="button"
            onClick={handleSubmitAnswer}
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-60"
          >
            {submitting ? 'Проверяем...' : 'Дать ответ'}
          </button>

          {submitError && (
            <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {submitError}
            </div>
          )}

          {feedback === 'correct' && (
            <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
              Верно!
            </div>
          )}
          {feedback === 'incorrect' && (
            <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              Неверно. Попробуйте ещё раз.
            </div>
          )}
          {feedback === 'no_reference' && (
            <div className="rounded-2xl border border-sky-500/30 bg-sky-500/10 px-4 py-3 text-sm text-sky-200">
              Ответ сохранён.
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={taskIndex <= 0}
              onClick={() => setTaskIndex((value) => Math.max(0, value - 1))}
              className="rounded-xl border border-slate-700 px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
            >
              Назад
            </button>
            <button
              type="button"
              disabled={taskIndex >= tasks.length - 1}
              onClick={() => setTaskIndex((value) => Math.min(tasks.length - 1, value + 1))}
              className="rounded-xl border border-slate-700 px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
            >
              Далее
            </button>
          </div>
        </>
      ) : (
        <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-500">
          В этом домашнем задании пока нет задач.
        </div>
      )}

      {assignment.status !== 'submitted' && assignment.status !== 'completed' && (
        <button
          type="button"
          onClick={handleFinishHomework}
          disabled={!canSubmitHomework || finishing}
          className="flex w-full items-center justify-center gap-2 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm font-semibold text-emerald-200 disabled:opacity-50"
        >
          {finishing ? 'Сдаём...' : 'Сдать домашнее задание'}
        </button>
      )}

      {finishError && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {finishError}
        </div>
      )}
    </div>
  );
}
