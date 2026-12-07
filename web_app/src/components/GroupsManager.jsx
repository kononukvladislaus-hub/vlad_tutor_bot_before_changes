import { useCallback, useEffect, useState } from 'react';
import { CalendarPlus, Loader2, Trash2, UserPlus, Users } from 'lucide-react';
import {
  addGroupMember,
  createStudentGroup,
  deleteStudentGroup,
  extendStudentSubscription,
  fetchAdminGroups,
  removeGroupMember,
} from '../api/client';

function ExtendSubscriptionForm({ telegramId, defaultStudentId = '', onDone }) {
  const [studentId, setStudentId] = useState(defaultStudentId);
  const [days, setDays] = useState('30');
  const [until, setUntil] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [ok, setOk] = useState(null);

  useEffect(() => {
    setStudentId(defaultStudentId || '');
  }, [defaultStudentId]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    const studentTelegramId = Number(studentId);
    if (!Number.isFinite(studentTelegramId) || studentTelegramId <= 0) {
      setError('Укажите корректный Telegram ID');
      return;
    }

    setSaving(true);
    setError(null);
    setOk(null);
    try {
      const payload = { telegram_id: telegramId };
      if (until.trim()) {
        payload.until = until.trim();
      } else {
        const parsedDays = Number(days);
        payload.days = Number.isFinite(parsedDays) && parsedDays > 0 ? parsedDays : 30;
      }
      const data = await extendStudentSubscription(studentTelegramId, payload);
      setOk(
        `Ученик ${data.telegram_id}: статус «${data.role_label}», до ${
          data.subscription_until_display || '—'
        }`,
      );
      onDone?.();
    } catch (err) {
      setError(err.message || 'Не удалось продлить подписку');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-2 rounded-2xl border border-emerald-500/20 bg-emerald-500/5 p-3"
    >
      <p className="text-xs font-medium text-emerald-200">Продлить подписку</p>
      <div className="grid grid-cols-2 gap-2">
        <input
          type="number"
          value={studentId}
          onChange={(event) => setStudentId(event.target.value)}
          placeholder="Telegram ID"
          className="form-control col-span-2"
          required
        />
        <input
          type="number"
          min="1"
          value={days}
          onChange={(event) => setDays(event.target.value)}
          placeholder="Дней (+)"
          className="form-control"
          disabled={Boolean(until.trim())}
        />
        <input
          type="date"
          value={until}
          onChange={(event) => setUntil(event.target.value)}
          className="form-control"
          title="Или точная дата окончания"
        />
      </div>
      <button
        type="submit"
        disabled={saving}
        className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
      >
        {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CalendarPlus className="h-3.5 w-3.5" />}
        Сохранить подписку
      </button>
      {error && <p className="text-xs text-rose-300">{error}</p>}
      {ok && <p className="text-xs text-emerald-300">{ok}</p>}
    </form>
  );
}

function GroupCard({
  group,
  telegramId,
  onUpdated,
  onDelete,
  deleting,
}) {
  const [memberId, setMemberId] = useState('');
  const [adding, setAdding] = useState(false);
  const [removingId, setRemovingId] = useState(null);
  const [error, setError] = useState(null);
  const [extendFor, setExtendFor] = useState('');

  const handleAddMember = async (event) => {
    event.preventDefault();
    const studentTelegramId = Number(memberId);
    if (!Number.isFinite(studentTelegramId) || studentTelegramId <= 0) {
      setError('Укажите корректный Telegram ID');
      return;
    }

    setAdding(true);
    setError(null);
    try {
      await addGroupMember(group.group_id, {
        telegram_id: telegramId,
        student_telegram_id: studentTelegramId,
      });
      setMemberId('');
      onUpdated();
    } catch (err) {
      setError(err.message || 'Не удалось добавить ученика');
    } finally {
      setAdding(false);
    }
  };

  const handleRemove = async (studentTelegramId) => {
    setRemovingId(studentTelegramId);
    setError(null);
    try {
      await removeGroupMember(group.group_id, studentTelegramId, telegramId);
      onUpdated();
    } catch (err) {
      setError(err.message || 'Не удалось удалить ученика');
    } finally {
      setRemovingId(null);
    }
  };

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{group.name}</p>
          {group.description && (
            <p className="mt-1 text-xs text-slate-400">{group.description}</p>
          )}
          <p className="mt-1 text-xs text-slate-500">{group.member_count} ученик(ов)</p>
        </div>
        <button
          type="button"
          onClick={() => onDelete(group.group_id)}
          disabled={deleting}
          className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Удалить
        </button>
      </div>

      <div className="mb-3 space-y-1">
        {group.members.map((member) => (
          <div
            key={member.member_id}
            className="flex flex-col gap-1 rounded-lg bg-slate-950/50 px-3 py-2 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-300">
                {member.student_display_name} · id {member.student_telegram_id}
              </span>
              <button
                type="button"
                onClick={() => handleRemove(member.student_telegram_id)}
                disabled={removingId === member.student_telegram_id}
                className="text-rose-300 hover:text-rose-200 disabled:opacity-50"
              >
                убрать
              </button>
            </div>
            <div className="flex items-center justify-between gap-2 text-[11px] text-slate-500">
              <span>
                {member.subscription_until_display
                  ? `до ${member.subscription_until_display}`
                  : 'срок не задан'}
                {member.subscription_active === false ? ' · истекла' : ''}
              </span>
              <button
                type="button"
                className="text-emerald-300 hover:text-emerald-200"
                onClick={() => setExtendFor(String(member.student_telegram_id))}
              >
                продлить
              </button>
            </div>
          </div>
        ))}
        {!group.members.length && (
          <p className="text-xs text-slate-500">В группе пока нет учеников.</p>
        )}
      </div>

      {extendFor ? (
        <div className="mb-3">
          <ExtendSubscriptionForm
            telegramId={telegramId}
            defaultStudentId={extendFor}
            onDone={() => {
              setExtendFor('');
              onUpdated();
            }}
          />
        </div>
      ) : null}

      <form onSubmit={handleAddMember} className="flex gap-2">
        <input
          type="number"
          value={memberId}
          onChange={(event) => setMemberId(event.target.value)}
          placeholder="Telegram ID ученика"
          className="form-control"
        />
        <button
          type="submit"
          disabled={adding}
          className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-violet-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
        >
          {adding ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UserPlus className="h-3.5 w-3.5" />}
          Добавить
        </button>
      </form>

      {error && (
        <p className="mt-2 text-xs text-rose-300">{error}</p>
      )}
    </article>
  );
}

export default function GroupsManager({ telegramId, onGroupsChange }) {
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [creating, setCreating] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [form, setForm] = useState({ name: '', description: '' });

  const loadGroups = useCallback(async () => {
    if (!telegramId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminGroups(telegramId);
      setGroups(data);
      onGroupsChange?.(data);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить группы');
      setGroups([]);
      onGroupsChange?.([]);
    } finally {
      setLoading(false);
    }
  }, [telegramId, onGroupsChange]);

  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  const handleCreate = async (event) => {
    event.preventDefault();
    if (!telegramId || !form.name.trim()) return;

    setCreating(true);
    setError(null);
    try {
      await createStudentGroup({
        telegram_id: telegramId,
        name: form.name.trim(),
        description: form.description.trim() || null,
      });
      setForm({ name: '', description: '' });
      await loadGroups();
    } catch (err) {
      setError(err.message || 'Не удалось создать группу');
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (groupId) => {
    if (!window.confirm('Удалить группу?')) return;
    setDeletingId(groupId);
    try {
      await deleteStudentGroup(groupId, telegramId);
      await loadGroups();
    } catch (err) {
      setError(err.message || 'Не удалось удалить группу');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="space-y-4 rounded-3xl border border-violet-500/20 bg-violet-500/5 p-4">
      <div className="flex items-center gap-2">
        <Users className="h-5 w-5 text-violet-300" />
        <h2 className="text-base font-semibold text-white">Группы учеников</h2>
      </div>

      <ExtendSubscriptionForm telegramId={telegramId} onDone={loadGroups} />

      <form onSubmit={handleCreate} className="grid grid-cols-2 gap-2 rounded-2xl border border-slate-800 bg-slate-950/50 p-4">
        <div className="col-span-2">
          <label className="mb-1 block text-[11px] text-slate-500">Название группы</label>
          <input
            type="text"
            value={form.name}
            onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
            placeholder="Физика 11 класс — Группа А"
            className="form-control"
            required
          />
        </div>
        <div className="col-span-2">
          <label className="mb-1 block text-[11px] text-slate-500">Описание</label>
          <input
            type="text"
            value={form.description}
            onChange={(event) => setForm((prev) => ({ ...prev, description: event.target.value }))}
            className="form-control"
          />
        </div>
        <button
          type="submit"
          disabled={creating}
          className="col-span-2 flex items-center justify-center gap-2 rounded-2xl bg-violet-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
        >
          {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          {creating ? 'Создаём...' : 'Создать группу'}
        </button>
      </form>

      {loading && (
        <div className="flex min-h-[10vh] items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-violet-300" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="space-y-3">
        {groups.map((group) => (
          <GroupCard
            key={group.group_id}
            group={group}
            telegramId={telegramId}
            onUpdated={loadGroups}
            onDelete={handleDelete}
            deleting={deletingId === group.group_id}
          />
        ))}
        {!loading && !groups.length && (
          <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-500">
            Групп пока нет.
          </div>
        )}
      </div>
    </section>
  );
}
