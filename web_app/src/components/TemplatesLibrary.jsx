import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookMarked,
  Loader2,
  Send,
  Trash2,
} from 'lucide-react';
import {
  assignWorkTemplate,
  createWorkTemplate,
  deleteWorkTemplate,
  fetchAdminGroups,
  fetchAdminTasks,
  fetchAdminTemplates,
} from '../api/client';
import { BOOK_AUTHOR_BY_SUBJECT } from '../utils/kim';
import { TASK_USAGE_LABELS } from '../utils/taskScoring';

const SUBJECT_OPTIONS = [
  { id: 'physics', label: 'Физика' },
  { id: 'math', label: 'Математика' },
];

const TYPE_OPTIONS = [
  { id: 'homework', label: 'ДЗ / тренировка' },
  { id: 'mock_exam', label: 'Пробник' },
];

function TemplateListItem({ item, onDelete, onAssign, deleting, assigning }) {
  const typeLabel = item.type === 'mock_exam' ? 'Пробник' : 'ДЗ';

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{item.title}</p>
          <p className="mt-1 text-xs text-slate-500">{item.label}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] text-violet-300">
              {item.subject === 'math' ? 'Математика' : 'Физика'}
            </span>
            <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-[11px] text-sky-300">
              {typeLabel}
            </span>
            {item.type === 'homework' && (
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
                {item.task_count} задач
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <button
            type="button"
            onClick={() => onAssign(item)}
            disabled={assigning}
            className="inline-flex items-center gap-1 rounded-xl border border-sky-500/30 px-2.5 py-1.5 text-xs text-sky-300 hover:bg-sky-500/10 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            Назначить
          </button>
          <button
            type="button"
            onClick={() => onDelete(item.template_id)}
            disabled={deleting}
            className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Удалить
          </button>
        </div>
      </div>
      {item.description && (
        <p className="mt-2 text-xs text-slate-400">{item.description}</p>
      )}
    </article>
  );
}

export default function TemplatesLibrary({ telegramId, groups, onAssigned }) {
  const [templates, setTemplates] = useState([]);
  const [authorTasks, setAuthorTasks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [creating, setCreating] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [assigningId, setAssigningId] = useState(null);
  const [assignTarget, setAssignTarget] = useState(null);
  const [assignForm, setAssignForm] = useState({
    mode: 'student',
    studentTelegramId: '',
    groupId: '',
    note: '',
  });
  const [assignResult, setAssignResult] = useState(null);
  const [createForm, setCreateForm] = useState({
    title: '',
    subject: 'physics',
    type: 'homework',
    description: '',
    bookYear: 2026,
    variantNumber: 1,
    selectedTaskIds: [],
  });

  const loadTemplates = useCallback(async () => {
    if (!telegramId) return;
    setLoading(true);
    setError(null);
    try {
      const [templateData, taskData] = await Promise.all([
        fetchAdminTemplates(telegramId),
        fetchAdminTasks(telegramId, { limit: 200 }),
      ]);
      setTemplates(templateData);
      setAuthorTasks(taskData);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить шаблоны');
      setTemplates([]);
    } finally {
      setLoading(false);
    }
  }, [telegramId]);

  useEffect(() => {
    loadTemplates();
  }, [loadTemplates]);

  const filteredTasks = useMemo(
    () => authorTasks.filter((task) => task.subject === createForm.subject),
    [authorTasks, createForm.subject],
  );

  const handleCreate = async (event) => {
    event.preventDefault();
    if (!telegramId) return;

    setCreating(true);
    setError(null);

    const tasksJson = createForm.type === 'homework'
      ? { task_ids: createForm.selectedTaskIds.map(Number) }
      : {
          book_author: BOOK_AUTHOR_BY_SUBJECT[createForm.subject],
          book_year: Number(createForm.bookYear),
          variant_number: Number(createForm.variantNumber),
          task_ids: [],
        };

    try {
      await createWorkTemplate({
        telegram_id: telegramId,
        title: createForm.title.trim(),
        subject: createForm.subject,
        type: createForm.type,
        tasks_json: tasksJson,
        description: createForm.description.trim() || null,
      });
      setCreateForm((prev) => ({
        ...prev,
        title: '',
        description: '',
        selectedTaskIds: [],
      }));
      await loadTemplates();
    } catch (err) {
      setError(err.message || 'Не удалось сохранить шаблон');
    } finally {
      setCreating(false);
    }
  };

  const toggleTaskSelection = (taskId) => {
    setCreateForm((prev) => {
      const selected = new Set(prev.selectedTaskIds);
      if (selected.has(taskId)) {
        selected.delete(taskId);
      } else {
        selected.add(taskId);
      }
      return { ...prev, selectedTaskIds: [...selected] };
    });
  };

  const handleDelete = async (templateId) => {
    if (!window.confirm('Удалить шаблон? Назначения сохранятся.')) return;
    setDeletingId(templateId);
    try {
      await deleteWorkTemplate(templateId, telegramId);
      await loadTemplates();
    } catch (err) {
      setError(err.message || 'Не удалось удалить шаблон');
    } finally {
      setDeletingId(null);
    }
  };

  const openAssign = (template) => {
    setAssignTarget(template);
    setAssignResult(null);
    setAssignForm({
      mode: 'student',
      studentTelegramId: '',
      groupId: groups[0]?.group_id ? String(groups[0].group_id) : '',
      note: '',
    });
  };

  const handleAssign = async (event) => {
    event.preventDefault();
    if (!assignTarget || !telegramId) return;

    setAssigningId(assignTarget.template_id);
    setAssignResult(null);
    setError(null);

    try {
      const payload = {
        telegram_id: telegramId,
        work_template_id: assignTarget.template_id,
        note: assignForm.note.trim() || null,
      };
      if (assignForm.mode === 'group') {
        payload.group_id = Number(assignForm.groupId);
      } else {
        payload.student_telegram_id = Number(assignForm.studentTelegramId);
      }

      const result = await assignWorkTemplate(payload);
      setAssignResult(result);
      setAssignTarget(null);
      onAssigned?.(result);
    } catch (err) {
      setError(err.message || 'Не удалось назначить шаблон');
    } finally {
      setAssigningId(null);
    }
  };

  return (
    <section className="space-y-4 rounded-3xl border border-indigo-500/20 bg-indigo-500/5 p-4">
      <div className="flex items-center gap-2">
        <BookMarked className="h-5 w-5 text-indigo-300" />
        <h2 className="text-base font-semibold text-white">Шаблоны работ / Библиотека ДЗ</h2>
      </div>
      <p className="text-sm text-slate-400">
        Сохраняйте комплекты заданий и пробников в единой базе для повторной выдачи ученикам
        и группам.
      </p>

      <form onSubmit={handleCreate} className="space-y-3 rounded-2xl border border-slate-800 bg-slate-950/50 p-4">
        <h3 className="text-sm font-semibold text-white">Сохранить новый шаблон</h3>
        <div className="grid grid-cols-2 gap-2">
          <div className="col-span-2">
            <label className="mb-1 block text-[11px] text-slate-500">Название</label>
            <input
              type="text"
              value={createForm.title}
              onChange={(event) => setCreateForm((prev) => ({ ...prev, title: event.target.value }))}
              placeholder="ДЗ №1: Кинематика"
              className="form-control"
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Предмет</label>
            <select
              value={createForm.subject}
              onChange={(event) => setCreateForm((prev) => ({
                ...prev,
                subject: event.target.value,
                selectedTaskIds: [],
              }))}
              className="form-control"
            >
              {SUBJECT_OPTIONS.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Тип</label>
            <select
              value={createForm.type}
              onChange={(event) => setCreateForm((prev) => ({ ...prev, type: event.target.value }))}
              className="form-control"
            >
              {TYPE_OPTIONS.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>
        </div>

        {createForm.type === 'homework' ? (
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">
              Задачи из авторской базы ({createForm.selectedTaskIds.length} выбрано)
            </label>
            <div className="max-h-40 space-y-1 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900/50 p-2">
              {filteredTasks.map((task) => (
                <label
                  key={task.id}
                  className="flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-slate-800/60"
                >
                  <input
                    type="checkbox"
                    checked={createForm.selectedTaskIds.includes(task.id)}
                    onChange={() => toggleTaskSelection(task.id)}
                    className="mt-1"
                  />
                  <span className="text-xs text-slate-300">
                    №{task.number} · {task.topic} · {TASK_USAGE_LABELS[task.usage_mode]}
                  </span>
                </label>
              ))}
              {!filteredTasks.length && (
                <p className="px-2 py-3 text-xs text-slate-500">
                  Нет авторских задач для этого предмета. Сначала добавьте задачи выше.
                </p>
              )}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[11px] text-slate-500">Год сборника</label>
              <input
                type="number"
                value={createForm.bookYear}
                onChange={(event) => setCreateForm((prev) => ({ ...prev, bookYear: event.target.value }))}
                className="form-control"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-500">Вариант</label>
              <input
                type="number"
                min={1}
                max={36}
                value={createForm.variantNumber}
                onChange={(event) => setCreateForm((prev) => ({ ...prev, variantNumber: event.target.value }))}
                className="form-control"
              />
            </div>
          </div>
        )}

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Описание</label>
          <input
            type="text"
            value={createForm.description}
            onChange={(event) => setCreateForm((prev) => ({ ...prev, description: event.target.value }))}
            className="form-control"
          />
        </div>

        <button
          type="submit"
          disabled={creating}
          className="flex w-full items-center justify-center gap-2 rounded-2xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
        >
          {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          {creating ? 'Сохраняем...' : 'Сохранить в библиотеку'}
        </button>
      </form>

      {assignTarget && (
        <form onSubmit={handleAssign} className="space-y-3 rounded-2xl border border-sky-500/30 bg-sky-500/10 p-4">
          <h3 className="text-sm font-semibold text-white">
            Назначить: {assignTarget.title}
          </h3>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setAssignForm((prev) => ({ ...prev, mode: 'student' }))}
              className={`rounded-xl px-3 py-2 text-xs ${
                assignForm.mode === 'student'
                  ? 'bg-sky-600 text-white'
                  : 'bg-slate-900/60 text-slate-400'
              }`}
            >
              Ученику
            </button>
            <button
              type="button"
              onClick={() => setAssignForm((prev) => ({ ...prev, mode: 'group' }))}
              className={`rounded-xl px-3 py-2 text-xs ${
                assignForm.mode === 'group'
                  ? 'bg-sky-600 text-white'
                  : 'bg-slate-900/60 text-slate-400'
              }`}
            >
              Группе
            </button>
          </div>
          {assignForm.mode === 'student' ? (
            <input
              type="number"
              value={assignForm.studentTelegramId}
              onChange={(event) => setAssignForm((prev) => ({
                ...prev,
                studentTelegramId: event.target.value,
              }))}
              placeholder="Telegram ID ученика"
              className="form-control"
              required
            />
          ) : (
            <select
              value={assignForm.groupId}
              onChange={(event) => setAssignForm((prev) => ({ ...prev, groupId: event.target.value }))}
              className="form-control"
              required
            >
              <option value="">Выберите группу</option>
              {groups.map((group) => (
                <option key={group.group_id} value={group.group_id}>
                  {group.name} ({group.member_count})
                </option>
              ))}
            </select>
          )}
          <input
            type="text"
            value={assignForm.note}
            onChange={(event) => setAssignForm((prev) => ({ ...prev, note: event.target.value }))}
            placeholder="Комментарий (необязательно)"
            className="form-control"
          />
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setAssignTarget(null)}
              className="rounded-xl border border-slate-700 px-3 py-2 text-sm text-slate-300"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={assigningId === assignTarget.template_id}
              className="rounded-xl bg-sky-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {assigningId === assignTarget.template_id ? 'Назначаем...' : 'Выдать'}
            </button>
          </div>
        </form>
      )}

      {assignResult && (
        <div className="space-y-2">
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100">
            Назначено: {assignResult.assigned_count}
            {assignResult.failed_count > 0 ? `, ошибок: ${assignResult.failed_count}` : ''}
            {assignResult.notifications_sent != null
              ? ` · уведомлений: ${assignResult.notifications_sent}`
              : ''}
          </div>
          {assignResult.notification_warnings?.length > 0 && (
            <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
              {assignResult.notification_warnings.map((warning) => (
                <p key={warning}>{warning}</p>
              ))}
            </div>
          )}
        </div>
      )}

      {loading && (
        <div className="flex min-h-[10vh] items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-indigo-300" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="space-y-3">
        {templates.map((item) => (
          <TemplateListItem
            key={item.template_id}
            item={item}
            onDelete={handleDelete}
            onAssign={openAssign}
            deleting={deletingId === item.template_id}
            assigning={assigningId === item.template_id}
          />
        ))}
        {!loading && !templates.length && (
          <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-500">
            Шаблонов пока нет. Сохраните первый комплект выше.
          </div>
        )}
      </div>
    </section>
  );
}
