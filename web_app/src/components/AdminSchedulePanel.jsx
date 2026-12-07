import { useEffect, useMemo, useRef, useState } from 'react';
import { CalendarDays, Loader2, Save, Trash2, Video } from 'lucide-react';
import {
  createScheduleEvent,
  deleteScheduleEvent,
  ensureDirectionGroups,
  fetchAdminGroups,
  fetchAdminSchedule,
  updateGroupWeeklySchedule,
} from '../api/client';
import { isAuthError } from '../api/authState';

const SUBJECT_OPTIONS = [
  { id: 'math', label: 'Профильная математика' },
  { id: 'physics', label: 'Физика' },
];

const SUBJECT_LABELS = Object.fromEntries(SUBJECT_OPTIONS.map((item) => [item.id, item.label]));

const WEEKDAYS = [
  { id: 0, label: 'Пн' },
  { id: 1, label: 'Вт' },
  { id: 2, label: 'Ср' },
  { id: 3, label: 'Чт' },
  { id: 4, label: 'Пт' },
  { id: 5, label: 'Сб' },
  { id: 6, label: 'Вс' },
];

const STATUS_LABELS = {
  upcoming: 'Скоро',
  live: 'Идёт сейчас',
  past: 'Завершено',
};

function formatDateTime(value) {
  return new Date(value).toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function toLocalInputValue(date) {
  const pad = (num) => String(num).padStart(2, '0');
  return [
    date.getFullYear(),
    pad(date.getMonth() + 1),
    pad(date.getDate()),
  ].join('-') + `T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function defaultFormState() {
  const start = new Date();
  start.setMinutes(0, 0, 0);
  start.setHours(start.getHours() + 1);
  const end = new Date(start);
  end.setHours(end.getHours() + 1);

  return {
    title: '',
    subject: 'physics',
    description: '',
    groupId: '',
    meetingUrl: '',
    startTime: toLocalInputValue(start),
    endTime: toLocalInputValue(end),
  };
}

function defaultWeeklySlots(existing) {
  if (Array.isArray(existing) && existing.length === 3) {
    return existing.map((slot, index) => ({
      weekday: Number(slot.weekday ?? index * 2),
      time: slot.time || '18:00',
      duration_min: Number(slot.duration_min || 90),
      title: slot.title || `Вебинар ${index + 1}`,
    }));
  }
  return [
    { weekday: 0, time: '18:00', duration_min: 90, title: 'Вебинар 1' },
    { weekday: 2, time: '18:00', duration_min: 90, title: 'Вебинар 2' },
    { weekday: 4, time: '18:00', duration_min: 90, title: 'Вебинар 3' },
  ];
}

function EventCard({ item, onDelete, deleting }) {
  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-2 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{item.title}</p>
          <p className="mt-1 text-xs text-slate-400">
            {SUBJECT_LABELS[item.subject] || item.subject_label || item.subject}
            {' · '}
            {item.audience_label}
            {item.group_slot ? ` (${item.group_slot})` : ''}
          </p>
        </div>
        <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
          {STATUS_LABELS[item.status] || item.status}
        </span>
      </div>

      <p className="text-xs text-slate-500">
        {formatDateTime(item.start_time)} — {formatDateTime(item.end_time)}
      </p>

      {item.description && (
        <p className="mt-2 text-sm text-slate-300">{item.description}</p>
      )}

      <div className="mt-3 flex items-center justify-between gap-2">
        {item.meeting_url ? (
          <a
            href={item.meeting_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs text-sky-300 hover:text-sky-200"
          >
            <Video className="h-3.5 w-3.5" />
            Ссылка на трансляцию
          </a>
        ) : (
          <span className="text-xs text-slate-500">Ссылка не указана</span>
        )}
        <button
          type="button"
          onClick={() => onDelete(item.event_id)}
          disabled={deleting}
          className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Удалить
        </button>
      </div>
    </article>
  );
}

export default function AdminSchedulePanel({ telegramId }) {
  const [events, setEvents] = useState([]);
  const [groups, setGroups] = useState([]);
  const [form, setForm] = useState(defaultFormState);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [savingWeekly, setSavingWeekly] = useState(false);
  const [weeklyGroupId, setWeeklyGroupId] = useState('');
  const [weeklySlots, setWeeklySlots] = useState(defaultWeeklySlots());
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);
  const mountedRef = useRef(true);

  const directionGroups = useMemo(
    () => groups.filter((group) => group.direction && (group.slot === 'A' || group.slot === 'B')),
    [groups],
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const reloadData = async () => {
    if (!telegramId || !mountedRef.current) return;
    setLoading(true);
    setError(null);
    try {
      await ensureDirectionGroups().catch(() => null);
      const [scheduleItems, groupItems] = await Promise.all([
        fetchAdminSchedule(telegramId, { includePast: true }),
        fetchAdminGroups(telegramId),
      ]);
      if (!mountedRef.current) return;
      setEvents(scheduleItems);
      setGroups(groupItems);
      if (!weeklyGroupId && groupItems.length) {
        const first = groupItems.find((item) => item.direction && (item.slot === 'A' || item.slot === 'B'))
          || groupItems[0];
        setWeeklyGroupId(String(first.group_id));
        setWeeklySlots(defaultWeeklySlots(first.weekly_schedule));
      }
    } catch (err) {
      if (!mountedRef.current || isAuthError(err)) return;
      setError(err.message || 'Не удалось загрузить расписание');
    } finally {
      if (mountedRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    if (!telegramId) {
      setEvents([]);
      setGroups([]);
      setLoading(false);
      return undefined;
    }
    reloadData();
    return undefined;
  }, [telegramId]);

  useEffect(() => {
    if (!weeklyGroupId) return;
    const group = groups.find((item) => String(item.group_id) === String(weeklyGroupId));
    if (group) {
      setWeeklySlots(defaultWeeklySlots(group.weekly_schedule));
    }
  }, [weeklyGroupId, groups]);

  const handleCreate = async (event) => {
    event.preventDefault();
    setCreating(true);
    setError(null);
    setSuccess(null);

    try {
      await createScheduleEvent({
        title: form.title.trim(),
        subject: form.subject,
        description: form.description.trim() || null,
        group_id: form.groupId ? Number(form.groupId) : null,
        meeting_url: form.meetingUrl.trim() || null,
        start_time: new Date(form.startTime).toISOString(),
        end_time: new Date(form.endTime).toISOString(),
      });
      setForm(defaultFormState());
      setSuccess('Занятие добавлено в расписание');
      await reloadData();
    } catch (err) {
      setError(err.message || 'Не удалось создать занятие');
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (eventId) => {
    setDeletingId(eventId);
    setError(null);
    try {
      await deleteScheduleEvent(eventId, telegramId);
      await reloadData();
    } catch (err) {
      setError(err.message || 'Не удалось удалить занятие');
    } finally {
      setDeletingId(null);
    }
  };

  const handleSaveWeekly = async () => {
    if (!weeklyGroupId) return;
    setSavingWeekly(true);
    setError(null);
    setSuccess(null);
    try {
      await updateGroupWeeklySchedule(
        Number(weeklyGroupId),
        weeklySlots.map((slot) => ({
          weekday: Number(slot.weekday),
          time: slot.time,
          duration_min: Number(slot.duration_min) || 90,
          title: slot.title || 'Вебинар',
        })),
      );
      setSuccess('Недельное расписание группы обновлено (3 вебинара)');
      await reloadData();
    } catch (err) {
      setError(err.message || 'Не удалось сохранить расписание группы');
    } finally {
      setSavingWeekly(false);
    }
  };

  return (
    <section className="space-y-4 rounded-3xl border border-emerald-500/20 bg-gradient-to-br from-slate-900 to-emerald-950/20 p-4">
      <div className="flex items-center gap-2">
        <CalendarDays className="h-5 w-5 text-emerald-300" />
        <div>
          <h2 className="text-base font-semibold text-white">Расписание и вебинары</h2>
          <p className="text-xs text-slate-400">
            Группы А/Б по направлениям · ровно 3 вебинара в неделю
          </p>
        </div>
      </div>

      <div className="space-y-3 rounded-2xl border border-violet-500/20 bg-violet-500/5 p-4">
        <h3 className="text-sm font-semibold text-white">Расписание группы (А / Б)</h3>
        <select
          value={weeklyGroupId}
          onChange={(e) => setWeeklyGroupId(e.target.value)}
          className="form-control"
        >
          <option value="">Выберите группу</option>
          {directionGroups.map((group) => (
            <option key={group.group_id} value={group.group_id}>
              {group.name}
            </option>
          ))}
        </select>

        <div className="space-y-2">
          {weeklySlots.map((slot, index) => (
            <div key={index} className="grid grid-cols-12 gap-2 rounded-xl border border-white/5 bg-slate-950/40 p-2">
              <select
                value={slot.weekday}
                onChange={(e) => {
                  const weekday = Number(e.target.value);
                  setWeeklySlots((prev) => prev.map((item, i) => (
                    i === index ? { ...item, weekday } : item
                  )));
                }}
                className="form-control col-span-3"
              >
                {WEEKDAYS.map((day) => (
                  <option key={day.id} value={day.id}>{day.label}</option>
                ))}
              </select>
              <input
                type="time"
                value={slot.time}
                onChange={(e) => {
                  const time = e.target.value;
                  setWeeklySlots((prev) => prev.map((item, i) => (
                    i === index ? { ...item, time } : item
                  )));
                }}
                className="form-control col-span-3"
              />
              <input
                type="number"
                min={30}
                max={240}
                value={slot.duration_min}
                onChange={(e) => {
                  const duration_min = Number(e.target.value);
                  setWeeklySlots((prev) => prev.map((item, i) => (
                    i === index ? { ...item, duration_min } : item
                  )));
                }}
                className="form-control col-span-2"
                title="Минуты"
              />
              <input
                type="text"
                value={slot.title}
                onChange={(e) => {
                  const title = e.target.value;
                  setWeeklySlots((prev) => prev.map((item, i) => (
                    i === index ? { ...item, title } : item
                  )));
                }}
                className="form-control col-span-4"
                placeholder={`Вебинар ${index + 1}`}
              />
            </div>
          ))}
        </div>

        <button
          type="button"
          disabled={!weeklyGroupId || savingWeekly}
          onClick={handleSaveWeekly}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-violet-600 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {savingWeekly ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Сохранить расписание группы
        </button>
      </div>

      <form onSubmit={handleCreate} className="space-y-3 rounded-2xl border border-white/5 bg-slate-950/50 p-4">
        <h3 className="text-sm font-semibold text-white">Разовое занятие</h3>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Название</label>
          <input
            type="text"
            value={form.title}
            onChange={(e) => setForm((prev) => ({ ...prev, title: e.target.value }))}
            className="form-control"
            placeholder="Вебинар по механике"
            required
          />
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Направление</label>
            <select
              value={form.subject}
              onChange={(e) => setForm((prev) => ({ ...prev, subject: e.target.value }))}
              className="form-control"
            >
              {SUBJECT_OPTIONS.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Группа</label>
            <select
              value={form.groupId}
              onChange={(e) => setForm((prev) => ({ ...prev, groupId: e.target.value }))}
              className="form-control"
            >
              <option value="">Все ученики</option>
              {groups.map((group) => (
                <option key={group.group_id} value={group.group_id}>
                  {group.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Начало</label>
            <input
              type="datetime-local"
              value={form.startTime}
              onChange={(e) => setForm((prev) => ({ ...prev, startTime: e.target.value }))}
              className="form-control"
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Окончание</label>
            <input
              type="datetime-local"
              value={form.endTime}
              onChange={(e) => setForm((prev) => ({ ...prev, endTime: e.target.value }))}
              className="form-control"
              required
            />
          </div>
        </div>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Ссылка на трансляцию</label>
          <input
            type="url"
            value={form.meetingUrl}
            onChange={(e) => setForm((prev) => ({ ...prev, meetingUrl: e.target.value }))}
            className="form-control"
            placeholder="https://zoom.us/j/..."
          />
        </div>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Описание</label>
          <textarea
            value={form.description}
            onChange={(e) => setForm((prev) => ({ ...prev, description: e.target.value }))}
            className="form-control min-h-[80px]"
            placeholder="Тема занятия, что подготовить..."
          />
        </div>

        <button
          type="submit"
          disabled={creating}
          className="w-full rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {creating ? 'Сохраняем...' : 'Добавить занятие'}
        </button>
      </form>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {success && (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100">
          {success}
        </div>
      )}

      {loading ? (
        <div className="flex justify-center py-8 text-slate-400">
          <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
        </div>
      ) : (
        <div className="space-y-3">
          {events.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-400">
              Пока нет занятий в расписании
            </p>
          ) : (
            events.map((item) => (
              <EventCard
                key={item.event_id}
                item={item}
                onDelete={handleDelete}
                deleting={deletingId === item.event_id}
              />
            ))
          )}
        </div>
      )}
    </section>
  );
}
