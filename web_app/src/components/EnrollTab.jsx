import { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeftRight,
  Atom,
  Check,
  Loader2,
  Sigma,
  UserRound,
} from 'lucide-react';
import {
  enrollInDirection,
  fetchStudentDirections,
  transferDirectionGroup,
} from '../api/client';
import { isAuthError } from '../api/authState';

const ICON_MAP = {
  sigma: Sigma,
  atom: Atom,
};

const WEEKDAY = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const GROUP_SLOT_LABEL = { A: 'Группа А', B: 'Группа Б', I: 'Индивидуальное обучение' };

function formatWeekly(slots) {
  if (!slots?.length) return 'Расписание уточняется';
  return slots
    .map((slot) => `${slot.weekday_label || WEEKDAY[slot.weekday]} ${slot.time}`)
    .join(' · ');
}

function slotTitle(slot) {
  return GROUP_SLOT_LABEL[slot] || slot;
}

function DirectionCard({ item, selected, onSelect }) {
  const Icon = ICON_MAP[item.icon] || Sigma;
  const enrolled = Boolean(item.is_enrolled);
  const membership = item.my_membership;

  return (
    <button
      type="button"
      onClick={() => onSelect(item)}
      className={`relative flex min-h-[7.5rem] flex-col items-center justify-center gap-2 rounded-[1.35rem] border px-3 py-3 text-center transition-all duration-200 active:scale-[0.97] ${
        selected
          ? 'border-transparent bg-gradient-to-br shadow-lg ring-2 ring-white/20 ' + (item.accent || 'from-blue-600 to-violet-600')
          : enrolled
            ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-50 hover:border-emerald-400/50'
            : 'border-white/10 bg-slate-900/80 text-slate-200 hover:border-violet-400/40 hover:bg-slate-800'
      } ${selected ? 'text-white shadow-violet-900/30' : ''}`}
    >
      {enrolled && (
        <span className="absolute right-2 top-2 rounded-full bg-emerald-500 p-1 text-white shadow">
          <Check className="h-3 w-3" strokeWidth={3} />
        </span>
      )}
      <span
        className={`flex h-11 w-11 items-center justify-center rounded-2xl ${
          selected
            ? 'bg-white/15'
            : 'bg-gradient-to-br ' + (item.accent || 'from-slate-700 to-slate-600')
        }`}
      >
        <Icon className="h-5 w-5 text-white" />
      </span>
      <span className="text-[13px] font-semibold leading-tight">{item.label}</span>
      {enrolled ? (
        <span className={`text-[10px] font-medium ${selected ? 'text-white/80' : 'text-emerald-300/90'}`}>
          {membership?.slot_label || slotTitle(membership?.slot)}
        </span>
      ) : (
        <span className={`text-[10px] ${selected ? 'text-white/70' : 'text-slate-500'}`}>
          А · Б · инд.
        </span>
      )}
    </button>
  );
}

export default function EnrollTab() {
  const [directions, setDirections] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await fetchStudentDirections();
      setDirections(items);
      setSelectedId((prev) => {
        if (prev && items.some((item) => item.id === prev)) return prev;
        const enrolled = items.find((item) => item.is_enrolled);
        return enrolled?.id || items[0]?.id || null;
      });
    } catch (err) {
      if (!isAuthError(err)) {
        setError(err.message || 'Не удалось загрузить направления');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const selected = directions.find((item) => item.id === selectedId) || null;
  const membership = selected?.my_membership || null;
  const transferTargets = membership?.transfer_targets || [];

  const handleEnroll = async (slot) => {
    if (!selected) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const result = await enrollInDirection({ direction: selected.id, slot });
      setNotice(result.message);
      await load();
    } catch (err) {
      if (!isAuthError(err)) {
        setError(err.message || 'Не удалось записаться');
      }
    } finally {
      setBusy(false);
    }
  };

  const handleTransfer = async (targetSlot) => {
    if (!selected || !targetSlot) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const result = await transferDirectionGroup({
        direction: selected.id,
        target_slot: targetSlot,
      });
      setNotice(result.message);
      await load();
    } catch (err) {
      if (!isAuthError(err)) {
        setError(err.message || 'Не удалось подать заявку на смену');
      }
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center px-4 py-16 text-slate-400">
        <Loader2 className="h-6 w-6 animate-spin text-violet-400" />
      </div>
    );
  }

  return (
    <div className="space-y-4 px-4 pb-28">
      <section className="rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">
          Записаться на обучение
        </p>
        <h2 className="mt-1 text-lg font-semibold text-white">Выберите предмет</h2>
        <p className="mt-1 text-sm text-slate-400">
          Профильная математика и физика · группы А/Б (3 вебинара в неделю) или индивидуальный формат.
          После записи откроются «Мои ДЗ» и «Расписание и Вебинары». Индивидуальный формат и смена
          группы — после одобрения администратором.
        </p>

        <div className="mt-4 grid grid-cols-2 gap-2.5">
          {directions.map((item) => (
            <DirectionCard
              key={item.id}
              item={item}
              selected={selectedId === item.id}
              onSelect={(direction) => setSelectedId(direction.id)}
            />
          ))}
        </div>
      </section>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100">
          {notice}
        </div>
      )}

      {selected && (
        <section className="space-y-3 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">
              {selected.label}
            </p>
            {selected.is_enrolled ? (
              <p className="mt-1 text-base font-semibold text-white">
                Ваш формат: {membership?.slot_label || slotTitle(membership?.slot)}
              </p>
            ) : (
              <p className="mt-1 text-base font-semibold text-white">Выберите группу или формат</p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            {['A', 'B'].map((slot) => {
              const group = slot === 'A' ? selected.group_a : selected.group_b;
              const isMine = membership?.slot === slot;
              return (
                <div
                  key={slot}
                  className={`rounded-2xl border p-3 ${
                    isMine
                      ? 'border-emerald-400/40 bg-emerald-500/15'
                      : 'border-white/10 bg-slate-950/40'
                  }`}
                >
                  <p className="text-sm font-semibold text-white">{slotTitle(slot)}</p>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                    {formatWeekly(group?.weekly_schedule)}
                  </p>
                  <p className="mt-2 text-[11px] text-slate-500">
                    {group?.member_count ?? 0} уч.
                  </p>
                  {!selected.is_enrolled && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleEnroll(slot)}
                      className="mt-3 w-full rounded-xl bg-gradient-to-br from-blue-600 to-violet-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      Записаться
                    </button>
                  )}
                  {isMine && (
                    <p className="mt-3 text-center text-[11px] font-medium text-emerald-300">
                      Ваша группа
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {!selected.is_enrolled && (
            <button
              type="button"
              disabled={busy}
              onClick={() => handleEnroll('I')}
              className="inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-amber-500/40 bg-amber-500/15 px-4 py-3 text-sm font-semibold text-amber-900 transition hover:bg-amber-500/25 disabled:opacity-50"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <UserRound className="h-4 w-4" />
              )}
              Записаться на индивидуальное обучение
            </button>
          )}

          {selected.is_enrolled && membership?.is_individual && (
            <div className="rounded-2xl border border-amber-500/40 bg-amber-500/15 px-4 py-3 text-sm text-amber-900">
              Вы на индивидуальном обучении по предмету «{selected.label}».
            </div>
          )}

          {selected.is_enrolled && transferTargets.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Заявка на смену группы или формата
              </p>
              {transferTargets.map((target) => (
                <button
                  key={target.slot}
                  type="button"
                  disabled={busy}
                  onClick={() => handleTransfer(target.slot)}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-violet-500/40 bg-violet-500/15 px-4 py-3 text-sm font-semibold text-violet-900 transition hover:bg-violet-500/25 disabled:opacity-50"
                >
                  {busy ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <ArrowLeftRight className="h-4 w-4" />
                  )}
                  {target.slot === 'I'
                    ? 'Перейти на индивидуальное обучение'
                    : `Перейти в ${target.slot_label || slotTitle(target.slot)}`}
                </button>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
