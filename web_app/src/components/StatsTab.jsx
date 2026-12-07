import { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  ArrowRight,
  Award,
  BookOpenCheck,
  Flame,
  Layers,
  Loader2,
  Target,
  Trophy,
} from 'lucide-react';

const SUBJECT_LABELS = {
  math: 'Математика',
  physics: 'Физика',
};

const AUTHOR_LABELS = {
  yashchenko: 'Ященко',
  demidova: 'Демидова',
};

const ASSIGNMENT_STATUS = {
  assigned: {
    label: 'Назначен',
    className: 'bg-violet-500/15 text-violet-300',
  },
  in_progress: {
    label: 'В процессе',
    className: 'bg-amber-500/15 text-amber-300',
  },
  submitted: {
    label: 'Сдан на проверку',
    className: 'bg-sky-500/15 text-sky-300',
  },
  completed: {
    label: 'Завершён',
    className: 'bg-emerald-500/15 text-emerald-300',
  },
  cancelled: {
    label: 'Отменён',
    className: 'bg-slate-500/15 text-slate-400',
  },
};

function formatAssignmentTitle(assignment) {
  const subject = SUBJECT_LABELS[assignment.subject] ?? assignment.subject;
  const author = AUTHOR_LABELS[assignment.book_author] ?? assignment.book_author;
  return `${subject} · ${author} ${assignment.book_year} · вариант ${assignment.variant_number}`;
}

function getAssignmentAction(assignment) {
  if (assignment.can_continue_mock_exam) {
    return { label: 'Продолжить пробник', mode: 'mock_exam', disabled: false };
  }
  if (assignment.can_start_mock_exam) {
    return { label: 'Сдать пробник', mode: 'mock_exam', disabled: false };
  }
  if (assignment.status === 'submitted') {
    return { label: 'На проверке', mode: 'drill', disabled: true };
  }
  if (assignment.status === 'completed') {
    return { label: 'Открыть вариант', mode: 'drill', disabled: false };
  }
  return null;
}

function DrillStatsPanel({ drill, daily }) {
  const accuracy = drill.accuracy_percent ?? 0;

  return (
    <>
      <div className="grid grid-cols-3 gap-3">
        <div className="rounded-2xl border border-white/5 bg-slate-900/70 p-3">
          <Layers className="mb-2 h-4 w-4 text-blue-400" />
          <p className="text-[11px] text-slate-400">Все решено</p>
          <p className="text-xl font-bold text-white">{drill.total_solved}</p>
        </div>
        <div className="rounded-2xl border border-white/5 bg-slate-900/70 p-3">
          <Target className="mb-2 h-4 w-4 text-violet-400" />
          <p className="text-[11px] text-slate-400">Правильных</p>
          <p className="text-xl font-bold text-white">{accuracy}%</p>
        </div>
        <div className="rounded-2xl border border-white/5 bg-slate-900/70 p-3">
          <Flame className="mb-2 h-4 w-4 text-orange-400" />
          <p className="text-[11px] text-slate-400">Streak</p>
          <p className="text-xl font-bold text-white">{drill.streak_days} дн.</p>
        </div>
      </div>

      <section className="rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Динамика ответов</h2>
          <span className="text-xs text-slate-500">7 дней · нарешка</span>
        </div>

        <div className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={daily} margin={{ top: 10, right: 8, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="correctGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#34d399" stopOpacity={0.45} />
                  <stop offset="95%" stopColor="#34d399" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="incorrectGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#fb7185" stopOpacity={0.45} />
                  <stop offset="95%" stopColor="#fb7185" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
              <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
              <YAxis allowDecimals={false} stroke="#64748b" fontSize={11} />
              <Tooltip
                contentStyle={{
                  background: '#111827',
                  border: '1px solid #312e81',
                  borderRadius: '12px',
                  color: '#fff',
                }}
              />
              <Area
                type="monotone"
                dataKey="correct"
                name="Верно"
                stroke="#34d399"
                fill="url(#correctGradient)"
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="incorrect"
                name="Неверно"
                stroke="#fb7185"
                fill="url(#incorrectGradient)"
                strokeWidth={2}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </section>
    </>
  );
}

function AssignmentCard({ assignment, sessionResult, onOpen }) {
  const status = ASSIGNMENT_STATUS[assignment.status] ?? {
    label: assignment.status,
    className: 'bg-slate-500/15 text-slate-400',
  };
  const action = getAssignmentAction(assignment);

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{formatAssignmentTitle(assignment)}</p>
          {assignment.created_at && (
            <p className="mt-1 text-xs text-slate-500">
              Назначен {new Date(assignment.created_at).toLocaleString('ru-RU')}
            </p>
          )}
        </div>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${status.className}`}>
          {status.label}
        </span>
      </div>

      {assignment.note && (
        <div className="mb-3 rounded-xl border border-slate-800 bg-[#12141c] px-3 py-2 text-xs text-slate-300">
          <span className="font-medium text-slate-400">Комментарий репетитора: </span>
          {assignment.note}
        </div>
      )}

      {sessionResult && (
        <div className="mb-3 grid grid-cols-2 gap-2 text-sm">
          <div className="rounded-xl bg-slate-950/60 px-3 py-2">
            <p className="text-[11px] text-slate-500">1-я часть</p>
            <p className="font-semibold text-violet-300">
              {sessionResult.part1_primary_score ?? 0}/{sessionResult.part1_primary_max ?? '—'} перв.
            </p>
          </div>
          <div className="rounded-xl bg-slate-950/60 px-3 py-2">
            <p className="text-[11px] text-slate-500">Итог</p>
            <p className="font-semibold text-blue-300">
              {sessionResult.test_score != null
                ? `${sessionResult.test_score}/${sessionResult.test_score_max ?? 100} тест.`
                : sessionResult.part2_review_status === 'pending'
                  ? '2-я часть на проверке'
                  : 'ожидает проверки'}
            </p>
          </div>
        </div>
      )}

      {action && (
        <button
          type="button"
          onClick={() => onOpen?.(assignment, action.mode)}
          disabled={action.disabled}
          className={`flex w-full items-center justify-center gap-2 rounded-2xl px-4 py-3 text-sm font-semibold transition ${
            action.disabled
              ? 'cursor-not-allowed bg-slate-800 text-slate-500'
              : action.mode === 'mock_exam'
                ? 'bg-amber-500 text-slate-950 hover:opacity-95'
                : 'bg-violet-600 text-white hover:bg-violet-500'
          }`}
        >
          {action.mode === 'mock_exam' ? (
            <BookOpenCheck className="h-4 w-4" />
          ) : (
            <ArrowRight className="h-4 w-4" />
          )}
          {action.label}
        </button>
      )}
    </article>
  );
}

function formatExamLabel(exam) {
  if (exam?.label) {
    const parts = String(exam.label).split(' · ');
    const subject = SUBJECT_LABELS[parts[0]] ?? parts[0];
    const author = AUTHOR_LABELS[parts[1]] ?? parts[1];
    const rest = parts.slice(2).join(' · ');
    return [subject, author, rest].filter(Boolean).join(' · ');
  }
  return 'Пробник';
}

function formatExamDate(exam) {
  const raw = exam?.finished_at || exam?.started_at;
  if (!raw) return null;
  try {
    return new Date(raw).toLocaleString('ru-RU', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
  } catch {
    return null;
  }
}

function MockExamResultCard({ exam }) {
  const dateLabel = formatExamDate(exam);
  const hasScore = exam.test_score != null;
  const scoreValue = hasScore ? Number(exam.test_score) : null;

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{formatExamLabel(exam)}</p>
          {dateLabel && (
            <p className="mt-1 text-xs text-slate-500">{dateLabel}</p>
          )}
        </div>
        <span className="shrink-0 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
          {exam.status === 'completed' ? 'Завершён' : exam.status}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2 text-sm">
        <div className="rounded-xl bg-slate-950/60 px-3 py-2">
          <p className="text-[11px] text-slate-500">1-я часть</p>
          <p className="font-semibold text-slate-100">
            {exam.part1_primary_score ?? 0}/{exam.part1_primary_max ?? '—'} перв.
          </p>
          {exam.part1_correct != null && exam.part1_total != null && (
            <p className="mt-0.5 text-[11px] text-slate-500">
              {exam.part1_correct}/{exam.part1_total} верно
            </p>
          )}
        </div>
        <div className="rounded-xl bg-slate-950/60 px-3 py-2">
          <p className="text-[11px] text-slate-500">Тестовый балл</p>
          <p className={`text-lg font-bold ${hasScore ? 'text-white' : 'text-slate-400'}`}>
            {hasScore
              ? `${scoreValue % 1 === 0 ? scoreValue.toFixed(0) : scoreValue}/${exam.test_score_max ?? 100}`
              : exam.part2_review_status === 'pending'
                ? 'на проверке'
                : '—'}
          </p>
        </div>
      </div>
    </article>
  );
}

function MockExamsPanel({ assignments, mockExams, onOpenAssignment }) {
  const sessionsById = Object.fromEntries(
    (mockExams ?? []).map((item) => [item.session_id, item]),
  );

  const activeAssignments = (assignments ?? []).filter(
    (item) => item.status !== 'cancelled',
  );

  const history = (mockExams ?? [])
    .filter((item) => item.status === 'completed' || item.test_score != null)
    .slice()
    .sort((a, b) => {
      const ta = new Date(a.finished_at || a.started_at || 0).getTime();
      const tb = new Date(b.finished_at || b.started_at || 0).getTime();
      return tb - ta;
    });

  if (!activeAssignments.length && !history.length) {
    return (
      <section className="rounded-3xl border border-dashed border-slate-700 bg-slate-900/40 p-8 text-center">
        <Trophy className="mx-auto mb-3 h-8 w-8 text-slate-500" />
        <p className="text-sm text-slate-400">
          Пока нет результатов пробников. После сдачи варианта баллы появятся здесь.
        </p>
      </section>
    );
  }

  return (
    <div className="space-y-4">
      {activeAssignments.length > 0 && (
        <>
          <section className="rounded-3xl border border-white/10 bg-slate-900/60 p-4">
            <div className="flex items-center gap-2">
              <Award className="h-4 w-4 text-slate-300" />
              <h2 className="text-sm font-semibold text-white">Назначенные пробники</h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Варианты, которые репетитор выдал вам на сдачу.
            </p>
          </section>

          <div className="space-y-3">
            {activeAssignments.map((assignment) => (
              <AssignmentCard
                key={assignment.assignment_id}
                assignment={assignment}
                sessionResult={
                  assignment.session_id ? sessionsById[assignment.session_id] : null
                }
                onOpen={onOpenAssignment}
              />
            ))}
          </div>
        </>
      )}

      {history.length > 0 && (
        <>
          <section className="rounded-3xl border border-white/10 bg-slate-900/60 p-4">
            <div className="flex items-center gap-2">
              <Trophy className="h-4 w-4 text-slate-300" />
              <h2 className="text-sm font-semibold text-white">Результаты пробников</h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              История сданных вариантов и тестовые баллы.
            </p>
          </section>

          <div className="space-y-3">
            {history.map((exam) => (
              <MockExamResultCard key={exam.session_id} exam={exam} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function StatsTab({
  summary,
  assignments,
  loading,
  error,
  onRefresh,
  onOpenAssignment,
}) {
  const [subTab, setSubTab] = useState('drill');

  if (loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center px-4 pb-28">
        <Loader2 className="h-6 w-6 animate-spin text-violet-400" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-3 px-4 pb-28">
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
        <button
          type="button"
          onClick={onRefresh}
            className="w-full rounded-2xl bg-violet-600 px-4 py-3 text-sm font-semibold text-white"
        >
          Повторить загрузку
        </button>
      </div>
    );
  }

  const drill = summary?.drill ?? {
    total_solved: 0,
    total_correct: 0,
    accuracy_percent: 0,
    streak_days: 0,
  };
  const daily = summary?.daily ?? [];
  const mockExams = summary?.mock_exams ?? [];
  const pendingAssignmentsCount = (assignments ?? []).filter(
    (item) => item.can_start_mock_exam || item.can_continue_mock_exam,
  ).length;

  return (
    <div className="space-y-4 px-4 pb-28">
      <div className="grid grid-cols-2 gap-2 rounded-2xl border border-white/5 bg-slate-900/50 p-1">
        <button
          type="button"
          onClick={() => setSubTab('drill')}
          className={`rounded-xl px-3 py-2 text-sm font-medium transition ${
            subTab === 'drill'
              ? 'bg-violet-600 text-white'
              : 'text-slate-400 hover:text-white'
          }`}
        >
          Нарешка
        </button>
        <button
          type="button"
          onClick={() => setSubTab('mock_exams')}
          className={`flex items-center justify-center gap-1 rounded-xl px-3 py-2 text-sm font-medium transition ${
            subTab === 'mock_exams'
              ? 'bg-violet-600 text-white'
              : 'text-slate-400 hover:text-white'
          }`}
        >
          <Award className="h-4 w-4" />
          Пробники
          {pendingAssignmentsCount > 0 ? ` (${pendingAssignmentsCount})` : ''}
        </button>
      </div>

      {subTab === 'drill' ? (
        <DrillStatsPanel drill={drill} daily={daily} />
      ) : (
        <MockExamsPanel
          assignments={assignments}
          mockExams={mockExams}
          onOpenAssignment={onOpenAssignment}
        />
      )}
    </div>
  );
}
