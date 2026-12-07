import { useCallback, useEffect, useMemo, useState } from 'react';
import { BookOpen, Loader2, Trash2 } from 'lucide-react';
import {
  deleteAdminTask,
  fetchAdminTasks,
} from '../api/client';
import { TASK_USAGE_LABELS, TASK_USAGE_MODE } from '../utils/taskScoring';
import CreateTaskForm from './CreateTaskForm';
import ImportTasksForm from './ImportTasksForm';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

const SUBJECT_OPTIONS = [
  { id: 'all', label: 'Все предметы' },
  { id: 'math', label: 'Математика' },
  { id: 'physics', label: 'Физика' },
];

const USAGE_FILTER_OPTIONS = [
  { id: 'all', label: 'Все типы' },
  { id: TASK_USAGE_MODE.PRACTICE, label: TASK_USAGE_LABELS.practice },
  { id: TASK_USAGE_MODE.MOCK_EXAM, label: TASK_USAGE_LABELS.mock_exam },
];

function mediaUrl(path) {
  if (!path) return null;
  if (path.startsWith('http')) return path;
  return `${API_BASE}${path}`;
}

function TaskListItem({ item, onDelete, deleting }) {
  const usageLabel = TASK_USAGE_LABELS[item.usage_mode] ?? item.usage_mode;
  const isMockExam = item.usage_mode === TASK_USAGE_MODE.MOCK_EXAM;

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-2 flex items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-white">
              №{item.number} · {item.topic}
            </span>
            <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] text-violet-300">
              {item.subject === 'math' ? 'Математика' : 'Физика'}
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[11px] ${
                isMockExam
                  ? 'bg-amber-500/15 text-amber-300'
                  : 'bg-emerald-500/15 text-emerald-300'
              }`}
            >
              {usageLabel}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Часть {item.part}
            {isMockExam
              ? ` · макс. ${item.primary_max} перв.`
              : ' · 1 балл (верно/неверно)'}
          </p>
        </div>

        <button
          type="button"
          onClick={() => onDelete(item.id)}
          disabled={deleting}
          className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Удалить
        </button>
      </div>

      <p className="line-clamp-3 whitespace-pre-wrap text-sm text-slate-300">{item.text}</p>

      {item.answer && (
        <p className="mt-2 text-xs text-emerald-300/90">Ключ: {item.answer}</p>
      )}

      {item.image_url && (
        <img
          src={mediaUrl(item.image_url)}
          alt={`Задача ${item.number}`}
          className="mt-3 max-h-40 w-full rounded-xl border border-slate-800 object-contain bg-black/40"
        />
      )}
    </article>
  );
}

export default function AdminTaskManager({ telegramId }) {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [subjectFilter, setSubjectFilter] = useState('all');
  const [usageFilter, setUsageFilter] = useState('all');
  const [topicFilter, setTopicFilter] = useState('');

  const loadTasks = useCallback(async () => {
    if (!telegramId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminTasks(telegramId, {
        subject: subjectFilter === 'all' ? undefined : subjectFilter,
        usageMode: usageFilter === 'all' ? undefined : usageFilter,
        topic: topicFilter.trim() || undefined,
      });
      setTasks(data);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить задачи');
      setTasks([]);
    } finally {
      setLoading(false);
    }
  }, [telegramId, subjectFilter, usageFilter, topicFilter]);

  useEffect(() => {
    loadTasks();
  }, [loadTasks]);

  const filteredCountLabel = useMemo(
    () => `${tasks.length} ${tasks.length === 1 ? 'задача' : 'задач'}`,
    [tasks.length],
  );

  const handleDelete = async (taskId) => {
    if (!telegramId) return;
    const confirmed = window.confirm('Удалить эту задачу? Действие необратимо.');
    if (!confirmed) return;

    setDeletingId(taskId);
    setError(null);
    try {
      await deleteAdminTask(taskId, telegramId);
      await loadTasks();
    } catch (err) {
      setError(err.message || 'Не удалось удалить задачу');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="space-y-4 rounded-3xl border border-teal-500/20 bg-teal-500/5 p-4">
      <div className="flex items-center gap-2">
        <BookOpen className="h-5 w-5 text-teal-300" />
        <h2 className="text-base font-semibold text-white">Авторские задачи</h2>
      </div>
      <p className="text-sm text-slate-400">
        Наполнение базы контента для тренировок и пробников. Для пробников используется
        официальная разбаловка, для тренировок — простой подсчёт верных ответов.
      </p>

      <ImportTasksForm telegramId={telegramId} onImported={loadTasks} />

      <CreateTaskForm telegramId={telegramId} onCreated={loadTasks} />

      <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-950/40 p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white">Список задач</h3>
          <span className="text-xs text-slate-500">{filteredCountLabel}</span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <select
            value={subjectFilter}
            onChange={(event) => setSubjectFilter(event.target.value)}
            className="form-control"
          >
            {SUBJECT_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>

          <select
            value={usageFilter}
            onChange={(event) => setUsageFilter(event.target.value)}
            className="form-control"
          >
            {USAGE_FILTER_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>

          <div className="col-span-2">
            <input
              type="text"
              value={topicFilter}
              onChange={(event) => setTopicFilter(event.target.value)}
              placeholder="Фильтр по теме"
              className="form-control"
            />
          </div>
        </div>

        {loading && (
          <div className="flex min-h-[12vh] items-center justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-teal-300" />
          </div>
        )}

        {error && (
          <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        {!loading && !tasks.length && (
          <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-500">
            Задач пока нет. Создайте первую через форму выше.
          </div>
        )}

        <div className="space-y-3">
          {tasks.map((item) => (
            <TaskListItem
              key={item.id}
              item={item}
              onDelete={handleDelete}
              deleting={deletingId === item.id}
            />
          ))}
        </div>
      </div>
    </section>
  );
}
