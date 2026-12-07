import { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  BarChart3,
  BookOpen,
  ChevronRight,
  Loader2,
  TrendingUp,
  Users,
} from 'lucide-react';
import {
  fetchAdminGroups,
  fetchGroupAnalytics,
  fetchStudentAnalytics,
} from '../api/client';
import { isAuthError } from '../api/authState';

const SUBJECT_LABELS = {
  math: 'Математика',
  physics: 'Физика',
};

const STATUS_LABELS = {
  assigned: 'Назначено',
  in_progress: 'В процессе',
  submitted: 'Сдано',
  completed: 'Проверено',
  cancelled: 'Отменено',
};

function MetricCard({ label, value, suffix = '', hint }) {
  return (
    <div className="rounded-2xl border border-white/5 bg-slate-950/60 px-3 py-3">
      <p className="text-[11px] uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-xl font-semibold text-white">
        {value ?? '—'}
        {value != null && suffix ? (
          <span className="ml-1 text-sm font-normal text-slate-400">{suffix}</span>
        ) : null}
      </p>
      {hint ? <p className="mt-1 text-[11px] text-slate-500">{hint}</p> : null}
    </div>
  );
}

function WeakTopicsList({ topics, emptyLabel = 'Нет явных проблемных тем' }) {
  if (!topics?.length) {
    return <p className="text-sm text-slate-500">{emptyLabel}</p>;
  }

  return (
    <div className="space-y-2">
      {topics.map((item) => (
        <div
          key={item.topic}
          className="flex items-center justify-between rounded-xl border border-white/5 bg-slate-950/50 px-3 py-2"
        >
          <p className="text-sm text-slate-200">{item.topic}</p>
          <div className="text-right">
            <p className="text-xs font-medium text-rose-300">
              {item.errors} ошибок
            </p>
            <p className="text-[11px] text-slate-500">
              {item.error_rate_percent}% из {item.attempts}
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}

function ScoreTimeline({ items }) {
  if (!items?.length) {
    return <p className="text-sm text-slate-500">Пока нет завершённых пробников с баллами.</p>;
  }

  const maxScore = Math.max(
    1,
    ...items.map((item) => Number(item.test_score_max) || 100),
  );

  return (
    <div className="space-y-2">
      {items.map((item, index) => {
        const score = Number(item.test_score);
        const safeScore = Number.isFinite(score) ? score : 0;
        const width = Math.min(100, Math.max(8, (safeScore / maxScore) * 100));
        return (
          <div key={`${item.date}-${index}`} className="rounded-xl bg-slate-950/50 px-3 py-2">
            <div className="mb-1 flex items-center justify-between gap-2 text-xs">
              <span className="text-slate-300">{item.label}</span>
              <span className="font-medium text-blue-300">
                {Number.isFinite(score) ? score : '—'}/{item.test_score_max ?? maxScore}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-violet-500 to-blue-500"
                style={{ width: `${width}%` }}
              />
            </div>
            {item.date ? (
              <p className="mt-1 text-[11px] text-slate-500">
                {new Date(item.date).toLocaleDateString('ru-RU')}
              </p>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

function DailyActivityChart({ items }) {
  if (!items?.length) return null;

  const maxValue = Math.max(
    1,
    ...items.map((item) => item.correct + item.incorrect),
  );

  return (
    <div className="flex items-end gap-1.5">
      {items.map((item) => {
        const total = item.correct + item.incorrect;
        const height = total ? Math.max(12, (total / maxValue) * 72) : 4;
        return (
          <div key={item.date} className="flex flex-1 flex-col items-center gap-1">
            <div
              className="w-full rounded-t-md bg-gradient-to-t from-violet-600 to-violet-400"
              style={{ height: `${height}px` }}
              title={`${item.label}: ${item.correct} верно, ${item.incorrect} ошибок`}
            />
            <span className="text-[10px] text-slate-500">{item.label}</span>
          </div>
        );
      })}
    </div>
  );
}

function GroupAnalyticsView({ data, onOpenStudent }) {
  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <MetricCard
          label="Средний балл"
          value={data.average_test_score}
          suffix={data.average_test_score != null ? 'тест.' : ''}
        />
        <MetricCard
          label="ДЗ сдано"
          value={data.homework_completion_percent}
          suffix="%"
          hint={`${data.homework_completed_total}/${data.homework_assigned_total}`}
        />
        <MetricCard
          label="Пробники"
          value={data.mock_exam_completion_percent}
          suffix="%"
          hint={`${data.mock_exam_completed_total}/${data.mock_exam_assigned_total}`}
        />
        <MetricCard label="Учеников" value={data.member_count} />
      </section>

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-amber-300" />
          <h3 className="text-sm font-semibold text-white">Западающие темы группы</h3>
        </div>
        <WeakTopicsList topics={data.weak_topics} />
      </section>

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2">
          <Users className="h-4 w-4 text-violet-300" />
          <h3 className="text-sm font-semibold text-white">Ученики</h3>
        </div>
        <div className="space-y-2">
          {data.students.map((student) => (
            <button
              key={student.student_id}
              type="button"
              onClick={() => onOpenStudent(student.student_id)}
              className="flex w-full items-center justify-between rounded-xl border border-white/5 bg-slate-950/50 px-3 py-3 text-left transition hover:border-violet-500/30"
            >
              <div>
                <p className="text-sm font-medium text-white">{student.display_name}</p>
                <p className="mt-1 text-xs text-slate-500">
                  Нарешка: {student.drill_accuracy_percent}% · ДЗ: {student.homework_completion_percent}%
                </p>
              </div>
              <div className="flex items-center gap-2">
                {student.average_test_score != null ? (
                  <span className="text-sm font-semibold text-blue-300">
                    {student.average_test_score} б.
                  </span>
                ) : (
                  <span className="text-xs text-slate-500">нет пробников</span>
                )}
                <ChevronRight className="h-4 w-4 text-slate-500" />
              </div>
            </button>
          ))}
          {!data.students.length && (
            <p className="text-sm text-slate-500">В группе пока нет учеников.</p>
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2">
          <BookOpen className="h-4 w-4 text-emerald-300" />
          <h3 className="text-sm font-semibold text-white">Последние назначения</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-xs">
            <thead>
              <tr className="text-slate-500">
                <th className="pb-2 pr-3 font-medium">Ученик</th>
                <th className="pb-2 pr-3 font-medium">Работа</th>
                <th className="pb-2 pr-3 font-medium">Тип</th>
                <th className="pb-2 font-medium">Статус</th>
              </tr>
            </thead>
            <tbody>
              {data.recent_assignments.map((item) => (
                <tr key={item.assignment_id} className="border-t border-white/5 text-slate-300">
                  <td className="py-2 pr-3">{item.student_display_name}</td>
                  <td className="py-2 pr-3">{item.template_title}</td>
                  <td className="py-2 pr-3">
                    {item.template_type === 'homework' ? 'ДЗ' : 'Пробник'}
                  </td>
                  <td className="py-2">{STATUS_LABELS[item.status] || item.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.recent_assignments.length && (
            <p className="text-sm text-slate-500">Назначений для этой группы пока нет.</p>
          )}
        </div>
      </section>
    </div>
  );
}

function StudentAnalyticsView({ data }) {
  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-violet-500/20 bg-gradient-to-br from-slate-900 to-violet-950/20 p-4">
        <h3 className="text-base font-semibold text-white">{data.display_name}</h3>
        <p className="mt-1 text-xs text-slate-400">
          Telegram ID: {data.student_telegram_id ?? '—'}
        </p>
      </section>

      <section className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <MetricCard
          label="Средний балл"
          value={data.average_test_score}
          suffix={data.average_test_score != null ? 'тест.' : ''}
        />
        <MetricCard label="Нарешка" value={data.drill_accuracy_percent} suffix="%" />
        <MetricCard label="ДЗ" value={data.homework_completion_percent} suffix="%" />
        <MetricCard label="Пробники" value={data.mock_exam_completion_percent} suffix="%" />
      </section>

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <h3 className="mb-3 text-sm font-semibold text-white">Динамика баллов</h3>
        <ScoreTimeline items={data.score_timeline} />
      </section>

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <h3 className="mb-3 text-sm font-semibold text-white">Активность за 14 дней</h3>
        <DailyActivityChart items={data.daily_activity} />
      </section>

      {data.subjects?.length > 0 && (
        <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">По предметам</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {data.subjects.map((item) => (
              <div
                key={item.subject}
                className="rounded-xl border border-white/5 bg-slate-950/50 px-3 py-2"
              >
                <p className="text-sm font-medium text-white">
                  {SUBJECT_LABELS[item.subject] || item.subject}
                </p>
                <p className="mt-1 text-xs text-slate-400">
                  Пробников: {item.sessions}
                  {item.average_test_score != null
                    ? ` · средний ${item.average_test_score}`
                    : ''}
                </p>
                <p className="text-xs text-slate-500">
                  1-я часть: {item.part1_accuracy_percent}%
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <h3 className="mb-3 text-sm font-semibold text-white">Проблемные темы</h3>
        <WeakTopicsList topics={data.weak_topics} />
      </section>

      {data.recent_errors?.length > 0 && (
        <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Последние ошибки</h3>
          <div className="space-y-2">
            {data.recent_errors.map((item, index) => (
              <div
                key={`${item.task_number}-${index}`}
                className="rounded-xl border border-rose-500/10 bg-rose-500/5 px-3 py-2"
              >
                <p className="text-sm text-rose-200">
                  {SUBJECT_LABELS[item.subject] || item.subject} · задание {item.task_number}
                </p>
                <p className="mt-1 text-xs text-slate-400">
                  Ответ: {item.user_answer || '—'}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
        <h3 className="mb-3 text-sm font-semibold text-white">История работ</h3>
        <div className="space-y-2">
          {data.work_assignments.map((item) => (
            <div
              key={item.work_assignment_id}
              className="rounded-xl border border-white/5 bg-slate-950/50 px-3 py-2"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm text-white">{item.template_title}</p>
                  <p className="text-xs text-slate-500">
                    {item.template_type === 'homework' ? 'ДЗ' : 'Пробник'} ·{' '}
                    {SUBJECT_LABELS[item.subject] || item.subject}
                  </p>
                </div>
                <span className="text-xs text-slate-400">
                  {STATUS_LABELS[item.status] || item.status}
                </span>
              </div>
            </div>
          ))}
          {!data.work_assignments.length && (
            <p className="text-sm text-slate-500">Назначенных работ пока нет.</p>
          )}
        </div>
      </section>
    </div>
  );
}

export default function AdminAnalytics({ telegramId }) {
  const [groups, setGroups] = useState([]);
  const [selectedGroupId, setSelectedGroupId] = useState('');
  const [groupData, setGroupData] = useState(null);
  const [studentData, setStudentData] = useState(null);
  const [selectedStudentId, setSelectedStudentId] = useState(null);
  const [loadingGroups, setLoadingGroups] = useState(true);
  const [loadingAnalytics, setLoadingAnalytics] = useState(false);
  const [error, setError] = useState(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!telegramId) {
      setGroups([]);
      setLoadingGroups(false);
      return undefined;
    }

    let cancelled = false;

    async function loadGroups() {
      setLoadingGroups(true);
      setError(null);
      try {
        const items = await fetchAdminGroups(telegramId);
        if (cancelled || !mountedRef.current) return;
        setGroups(items);
        if (items.length) {
          setSelectedGroupId((current) => current || String(items[0].group_id));
        }
      } catch (err) {
        if (cancelled || !mountedRef.current || isAuthError(err)) return;
        setError(err.message || 'Не удалось загрузить группы');
      } finally {
        if (!cancelled && mountedRef.current) {
          setLoadingGroups(false);
        }
      }
    }

    loadGroups();
    return () => {
      cancelled = true;
    };
  }, [telegramId]);

  useEffect(() => {
    if (!telegramId || !selectedGroupId) {
      setGroupData(null);
      return undefined;
    }

    let cancelled = false;

    async function loadGroupAnalytics() {
      setLoadingAnalytics(true);
      setError(null);
      setSelectedStudentId(null);
      setStudentData(null);
      try {
        const data = await fetchGroupAnalytics(Number(selectedGroupId), telegramId);
        if (cancelled || !mountedRef.current) return;
        setGroupData(data);
      } catch (err) {
        if (cancelled || !mountedRef.current || isAuthError(err)) return;
        setError(err.message || 'Не удалось загрузить аналитику группы');
      } finally {
        if (!cancelled && mountedRef.current) {
          setLoadingAnalytics(false);
        }
      }
    }

    loadGroupAnalytics();
    return () => {
      cancelled = true;
    };
  }, [selectedGroupId, telegramId]);

  const handleOpenStudent = async (studentId) => {
    if (!telegramId) return;

    setSelectedStudentId(studentId);
    setLoadingAnalytics(true);
    setError(null);
    setStudentData(null);
    try {
      const data = await fetchStudentAnalytics(studentId, telegramId);
      if (!mountedRef.current) return;
      setStudentData(data);
    } catch (err) {
      if (!mountedRef.current || isAuthError(err)) return;
      setError(err.message || 'Не удалось загрузить профиль ученика');
      setSelectedStudentId(null);
    } finally {
      if (mountedRef.current) {
        setLoadingAnalytics(false);
      }
    }
  };

  const handleBackToGroup = () => {
    setSelectedStudentId(null);
    setStudentData(null);
  };

  return (
    <section className="rounded-3xl border border-blue-500/20 bg-gradient-to-br from-slate-900 to-blue-950/20 p-4">
      <div className="mb-4 flex items-center gap-2">
        <BarChart3 className="h-5 w-5 text-blue-300" />
        <div>
          <h2 className="text-base font-semibold text-white">Статистика / Аналитика</h2>
          <p className="text-xs text-slate-400">
            Сводка по группе и индивидуальные профили учеников
          </p>
        </div>
      </div>

      {selectedStudentId && studentData ? (
        <div className="space-y-4">
          <button
            type="button"
            onClick={handleBackToGroup}
            className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
          >
            <ArrowLeft className="h-4 w-4" />
            К группе
          </button>
          <StudentAnalyticsView data={studentData} />
        </div>
      ) : (
        <div className="space-y-4">
          <div>
            <label htmlFor="analytics-group" className="mb-1 block text-xs text-slate-400">
              Группа
            </label>
            <select
              id="analytics-group"
              value={selectedGroupId}
              onChange={(event) => setSelectedGroupId(event.target.value)}
              disabled={loadingGroups || !groups.length}
              className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-sm text-white outline-none focus:border-blue-500/40"
            >
              {!groups.length ? (
                <option value="">Нет групп</option>
              ) : (
                groups.map((group) => (
                  <option key={group.group_id} value={group.group_id}>
                    {group.name} ({group.member_count})
                  </option>
                ))
              )}
            </select>
          </div>

          {loadingAnalytics && (
            <div className="flex min-h-[20vh] items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
            </div>
          )}

          {error && (
            <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          )}

          {!loadingAnalytics && groupData && (
            <GroupAnalyticsView data={groupData} onOpenStudent={handleOpenStudent} />
          )}
        </div>
      )}
    </section>
  );
}
