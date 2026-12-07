import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CalendarDays,
  Clock3,
  ExternalLink,
  Loader2,
  Radio,
  Video,
} from 'lucide-react';
import { fetchStudentSchedule } from '../api/client';
import { isAuthError } from '../api/authState';

const SUBJECT_LABELS = {
  math: 'Математика',
  physics: 'Физика',
};

const STATUS_STYLES = {
  upcoming: 'border-sky-500/30 bg-sky-500/10 text-sky-200',
  live: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200',
  past: 'border-slate-600/40 bg-slate-800/40 text-slate-400',
};

function formatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleTimeString('ru-RU', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatDateHeading(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Без даты';
  return date.toLocaleDateString('ru-RU', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
}

function groupEventsByDate(events) {
  const groups = new Map();

  events.forEach((event) => {
    const start = new Date(event.start_time);
    if (Number.isNaN(start.getTime())) {
      return;
    }
    const dateKey = start.toDateString();
    if (!groups.has(dateKey)) {
      groups.set(dateKey, {
        dateKey,
        heading: formatDateHeading(event.start_time),
        items: [],
      });
    }
    groups.get(dateKey).items.push(event);
  });

  return Array.from(groups.values());
}

function EventCard({ event }) {
  const isLive = event.status === 'live';
  const canJoin = Boolean(event.meeting_url) && event.status !== 'past';

  return (
    <article
      className={`rounded-2xl border p-4 ${
        isLive
          ? 'border-emerald-500/40 bg-gradient-to-br from-emerald-950/30 to-slate-900/80'
          : 'border-white/5 bg-slate-900/70'
      }`}
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{event.title}</p>
          <p className="mt-1 text-xs text-slate-400">
            {SUBJECT_LABELS[event.subject] || event.subject}
            {event.group_name ? ` · ${event.group_name}` : ' · Для всех'}
          </p>
        </div>
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${STATUS_STYLES[event.status]}`}>
          {event.status === 'live' ? 'В эфире' : event.status === 'upcoming' ? 'Скоро' : 'Завершено'}
        </span>
      </div>

      <div className="mb-3 flex items-center gap-3 text-xs text-slate-400">
        <span className="inline-flex items-center gap-1">
          <Clock3 className="h-3.5 w-3.5" />
          {formatTime(event.start_time)} — {formatTime(event.end_time)}
        </span>
      </div>

      {event.description && (
        <p className="mb-3 text-sm leading-relaxed text-slate-300">{event.description}</p>
      )}

      {canJoin ? (
        <a
          href={event.meeting_url}
          target="_blank"
          rel="noreferrer"
          className={`flex w-full items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold ${
            isLive
              ? 'bg-emerald-600 text-white hover:bg-emerald-500'
              : 'bg-violet-600 text-white hover:bg-violet-500'
          }`}
        >
          {isLive ? <Radio className="h-4 w-4" /> : <Video className="h-4 w-4" />}
          {isLive ? 'Подключиться сейчас' : 'Подключиться к вебинару'}
          <ExternalLink className="h-3.5 w-3.5 opacity-80" />
        </a>
      ) : (
        <div className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-slate-700 px-4 py-3 text-center text-xs text-slate-500">
          <Clock3 className="h-3.5 w-3.5 shrink-0 opacity-80" />
          {event.status === 'past'
            ? 'Занятие уже завершилось'
            : 'Ссылка на трансляцию появится позже'}
        </div>
      )}
    </article>
  );
}

export default function ScheduleTab({ telegramId }) {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showPast, setShowPast] = useState(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!telegramId) {
      setEvents([]);
      setLoading(false);
      return undefined;
    }

    let cancelled = false;

    async function loadEvents() {
      setLoading(true);
      setError(null);
      try {
        const data = await fetchStudentSchedule(telegramId, { includePast: showPast });
        if (cancelled || !mountedRef.current) return;
        setEvents(data);
      } catch (err) {
        if (cancelled || !mountedRef.current || isAuthError(err)) return;
        setError(err.message || 'Не удалось загрузить расписание');
        setEvents([]);
      } finally {
        if (!cancelled && mountedRef.current) {
          setLoading(false);
        }
      }
    }

    loadEvents();
    return () => {
      cancelled = true;
    };
  }, [telegramId, showPast]);

  const groupedEvents = useMemo(() => groupEventsByDate(events), [events]);
  const liveCount = events.filter((item) => item.status === 'live').length;
  const upcomingCount = events.filter((item) => item.status === 'upcoming').length;

  return (
    <div className="space-y-4 px-4 pb-28">
      <section className="rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <div className="flex items-center gap-2">
          <CalendarDays className="h-5 w-5 text-violet-300" />
          <div>
            <h2 className="text-base font-semibold text-white">Расписание и вебинары</h2>
            <p className="text-xs text-slate-400">
              {liveCount > 0
                ? `${liveCount} занятие идёт прямо сейчас`
                : `${upcomingCount} предстоящих занятий`}
            </p>
          </div>
        </div>
      </section>

      <div className="flex items-center justify-between rounded-2xl border border-white/5 bg-slate-900/50 px-3 py-2">
        <span className="text-xs text-slate-400">Показывать прошедшие</span>
        <button
          type="button"
          onClick={() => setShowPast((value) => !value)}
          className={`rounded-full px-3 py-1 text-xs font-medium ${
            showPast ? 'bg-violet-600 text-white' : 'bg-slate-800 text-slate-300'
          }`}
        >
          {showPast ? 'Да' : 'Нет'}
        </button>
      </div>

      {loading && (
        <div className="flex min-h-[20vh] items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !error && !groupedEvents.length && (
        <div className="rounded-3xl border border-dashed border-slate-700 p-8 text-center text-sm text-slate-500">
          {showPast
            ? 'В расписании пока нет занятий.'
            : 'Ближайших занятий нет. Загляните позже.'}
        </div>
      )}

      <div className="space-y-5">
        {groupedEvents.map((group) => (
          <section key={group.dateKey}>
            <h3 className="mb-3 text-sm font-medium capitalize text-slate-300">
              {group.heading}
            </h3>
            <div className="space-y-3">
              {group.items.map((event) => (
                <EventCard key={event.event_id} event={event} />
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
