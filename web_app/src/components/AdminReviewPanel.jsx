import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  Award,
  CheckCircle2,
  Clock3,
  Loader2,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import {
  cancelMockExamAssignment,
  createMockExamAssignment,
  fetchAdminAssignments,
  fetchAdminSessionDetail,
  fetchAdminSessions,
  scoreAdminSession,
} from '../api/client';
import AdminLibraryPanel from './AdminLibraryPanel';

const FILTERS = [
  { id: 'all', label: 'Все' },
  { id: 'pending', label: 'Ожидают' },
  { id: 'reviewed', label: 'Проверено' },
];

const ASSIGNMENT_STATUS_LABELS = {
  assigned: 'Назначен',
  in_progress: 'В процессе',
  submitted: 'Сдан',
  completed: 'Проверен',
  cancelled: 'Отменён',
};

const SUBJECT_OPTIONS = [
  { id: 'math', label: 'Математика', bookAuthor: 'yashchenko' },
  { id: 'physics', label: 'Физика', bookAuthor: 'demidova' },
];

function StatusBadge({ reviewStatus }) {
  if (reviewStatus === 'reviewed') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
        <CheckCircle2 className="h-3 w-3" />
        Проверено
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300">
      <Clock3 className="h-3 w-3" />
      Ожидает проверки
    </span>
  );
}

function SessionListItem({ item, onOpen }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(item.session_id)}
      className="w-full rounded-2xl border border-white/5 bg-slate-900/70 p-4 text-left transition hover:border-violet-500/30 hover:bg-slate-900"
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{item.student.display_name}</p>
          <p className="mt-1 text-xs text-slate-500">
            @{item.student.username || 'без username'} · id {item.student.telegram_id}
          </p>
        </div>
        <StatusBadge reviewStatus={item.review_status} />
      </div>

      <p className="text-sm text-violet-200">{item.label}</p>

      <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
        <div className="rounded-xl bg-slate-950/60 px-3 py-2">
          <p className="text-slate-500">1-я часть</p>
          <p className="font-semibold text-white">
            {item.part1_primary_score ?? 0}/{item.part1_primary_max ?? '—'}
          </p>
        </div>
        <div className="rounded-xl bg-slate-950/60 px-3 py-2">
          <p className="text-slate-500">2-я часть</p>
          <p className="font-semibold text-white">
            {item.part2_pending_count > 0
              ? `${item.part2_pending_count} ждут`
              : `${item.part2_submissions_count} реш.`}
          </p>
        </div>
      </div>

      {item.test_score != null && (
        <p className="mt-2 text-xs text-blue-300">
          Тестовый балл: {item.test_score}/{item.test_score_max ?? 100}
        </p>
      )}
    </button>
  );
}

function SessionDetail({
  detail,
  scoreDraft,
  onScoreChange,
  onCommentChange,
  onSave,
  saving,
  saveError,
  saveSuccess,
}) {
  return (
    <div className="space-y-4">
      <section className="rounded-3xl border border-white/5 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <p className="text-base font-semibold text-white">{detail.student.display_name}</p>
            <p className="mt-1 text-sm text-slate-400">{detail.label}</p>
          </div>
          <StatusBadge reviewStatus={detail.review_status} />
        </div>

        <div className="grid grid-cols-2 gap-2 text-sm">
          <div className="rounded-xl bg-slate-950/60 px-3 py-2">
            <p className="text-[11px] text-slate-500">1-я часть</p>
            <p className="font-semibold text-violet-300">
              {detail.part1_primary_score ?? 0}/{detail.part1_primary_max ?? '—'} перв.
            </p>
          </div>
          <div className="rounded-xl bg-slate-950/60 px-3 py-2">
            <p className="text-[11px] text-slate-500">Итог</p>
            <p className="font-semibold text-blue-300">
              {detail.test_score != null
                ? `${detail.test_score}/${detail.test_score_max ?? 100} тест.`
                : 'после проверки'}
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <h3 className="mb-3 text-sm font-semibold text-white">1-я часть — ответы ученика</h3>
        <div className="space-y-2">
          {detail.part1_attempts.map((attempt) => (
            <div
              key={attempt.attempt_id}
              className="rounded-xl border border-slate-800 bg-slate-950/50 px-3 py-2 text-sm"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-medium text-slate-200">№{attempt.task_number}</span>
                  <span className="ml-2 text-[11px] text-slate-500">
                    макс. {attempt.primary_max ?? 1} перв.
                  </span>
                </div>
                <span
                  className={
                    attempt.is_correct
                      ? 'text-emerald-300'
                      : attempt.is_correct === false
                        ? 'text-rose-300'
                        : 'text-slate-400'
                  }
                >
                  {attempt.is_correct === true
                    ? 'верно'
                    : attempt.is_correct === false
                      ? 'неверно'
                      : '—'}
                </span>
              </div>
              <p className="mt-1 text-slate-300">Ответ: {attempt.user_answer}</p>
              {attempt.reference_answer && (
                <p className="mt-1 text-xs text-emerald-300/90">
                  Ключ: {attempt.reference_answer}
                </p>
              )}
            </div>
          ))}
          {!detail.part1_attempts.length && (
            <p className="text-sm text-slate-500">Нет сохранённых ответов 1-й части.</p>
          )}
        </div>
      </section>

      <section className="space-y-3 rounded-3xl border border-amber-500/20 bg-amber-500/5 p-4">
        <h3 className="text-sm font-semibold text-amber-100">2-я часть — проверка</h3>

        {detail.part2_submissions.map((submission) => {
          const draft = scoreDraft[submission.submission_id] ?? {
            score: submission.primary_score ?? 0,
            comment: submission.teacher_comment ?? '',
          };

          return (
            <article
              key={submission.submission_id}
              className="rounded-2xl border border-slate-800 bg-slate-950/60 p-4"
            >
              <div className="mb-3 flex items-center justify-between gap-2">
                <p className="text-sm font-semibold text-white">
                  Задание №{submission.task_number}
                </p>
                <span className="text-xs text-slate-500">
                  макс. {submission.primary_max ?? 0} перв.
                </span>
              </div>

              {submission.answer_text && (
                <div className="mb-3 rounded-xl bg-slate-900/80 px-3 py-2 text-sm text-slate-300 whitespace-pre-wrap">
                  {submission.answer_text}
                </div>
              )}

              {submission.reference_answer && (
                <p className="mb-3 text-xs text-emerald-300/90">
                  Ключ: {submission.reference_answer}
                </p>
              )}

              {submission.attachment_url && (
                <a
                  href={submission.attachment_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mb-3 block overflow-hidden rounded-xl border border-slate-700"
                >
                  <img
                    src={submission.attachment_url}
                    alt={`Решение задания ${submission.task_number}`}
                    className="max-h-80 w-full object-contain bg-black/40"
                  />
                </a>
              )}

              <div className="grid grid-cols-[88px_1fr] gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-500">Балл</label>
                  <input
                    type="number"
                    min={0}
                    max={submission.primary_max ?? 0}
                    value={draft.score}
                    disabled={detail.review_status === 'reviewed'}
                    onChange={(event) =>
                      onScoreChange(
                        submission.submission_id,
                        event.target.value,
                        submission.primary_max ?? 0,
                      )
                    }
                    className="form-control"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-500">Комментарий</label>
                  <input
                    type="text"
                    value={draft.comment}
                    disabled={detail.review_status === 'reviewed'}
                    onChange={(event) =>
                      onCommentChange(submission.submission_id, event.target.value)
                    }
                    placeholder="Необязательно"
                    className="form-control"
                  />
                </div>
              </div>
            </article>
          );
        })}

        {!detail.part2_submissions.length && (
          <p className="text-sm text-slate-500">Нет решений 2-й части.</p>
        )}

        {detail.review_status !== 'reviewed' && detail.part2_submissions.length > 0 && (
          <button
            type="button"
            onClick={onSave}
            disabled={saving}
            className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-emerald-600 to-teal-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? 'Сохраняем...' : 'Сохранить проверку'}
          </button>
        )}

        {saveError && (
          <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {saveError}
          </div>
        )}

        {saveSuccess && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
            {saveSuccess}
          </div>
        )}
      </section>
    </div>
  );
}

function AssignmentListItem({ item, onCancel, cancelling }) {
  const canCancel = !['completed', 'cancelled'].includes(item.status);

  return (
    <article className="rounded-2xl border border-white/5 bg-slate-900/70 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{item.student_display_name}</p>
          <p className="mt-1 text-xs text-slate-500">
            id {item.student_telegram_id ?? '—'}
          </p>
        </div>
        <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] font-medium text-violet-300">
          {ASSIGNMENT_STATUS_LABELS[item.status] ?? item.status}
        </span>
      </div>

      <p className="mt-2 text-sm text-violet-200">{item.label}</p>

      {item.note && (
        <p className="mt-2 text-xs text-slate-400">Комментарий: {item.note}</p>
      )}

      {canCancel && (
        <button
          type="button"
          onClick={() => onCancel(item.assignment_id)}
          disabled={cancelling}
          className="mt-3 inline-flex items-center gap-1 rounded-xl border border-rose-500/30 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Отменить назначение
        </button>
      )}
    </article>
  );
}

function AssignmentsSection({ telegramId }) {
  const [assignments, setAssignments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState(null);
  const [createSuccess, setCreateSuccess] = useState(null);
  const [cancellingId, setCancellingId] = useState(null);
  const [form, setForm] = useState({
    studentTelegramId: '',
    subject: 'math',
    bookYear: 2026,
    variantNumber: 1,
    note: '',
  });

  const loadAssignments = useCallback(async () => {
    if (!telegramId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminAssignments(telegramId);
      setAssignments(data);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить назначения');
      setAssignments([]);
    } finally {
      setLoading(false);
    }
  }, [telegramId]);

  useEffect(() => {
    loadAssignments();
  }, [loadAssignments]);

  const handleCreate = async (event) => {
    event.preventDefault();
    if (!telegramId) return;

    const studentTelegramId = Number(form.studentTelegramId);
    if (!Number.isFinite(studentTelegramId) || studentTelegramId <= 0) {
      setCreateError('Укажите корректный Telegram ID ученика');
      return;
    }

    const subjectOption = SUBJECT_OPTIONS.find((item) => item.id === form.subject);

    setCreating(true);
    setCreateError(null);
    setCreateSuccess(null);

    try {
      await createMockExamAssignment({
        telegram_id: telegramId,
        student_telegram_id: studentTelegramId,
        subject: form.subject,
        book_author: subjectOption.bookAuthor,
        book_year: Number(form.bookYear),
        variant_number: Number(form.variantNumber),
        note: form.note.trim() || null,
      });
      setCreateSuccess('Пробник назначен ученику');
      setForm((prev) => ({ ...prev, note: '' }));
      await loadAssignments();
    } catch (err) {
      setCreateError(err.message || 'Не удалось назначить пробник');
    } finally {
      setCreating(false);
    }
  };

  const handleCancel = async (assignmentId) => {
    if (!telegramId) return;
    setCancellingId(assignmentId);
    setError(null);
    try {
      await cancelMockExamAssignment(assignmentId, telegramId);
      await loadAssignments();
    } catch (err) {
      setError(err.message || 'Не удалось отменить назначение');
    } finally {
      setCancellingId(null);
    }
  };

  return (
    <section className="space-y-4 rounded-3xl border border-amber-500/20 bg-amber-500/5 p-4">
      <div className="flex items-center gap-2">
        <Award className="h-5 w-5 text-amber-300" />
        <h2 className="text-base font-semibold text-white">Назначение пробников</h2>
      </div>
      <p className="text-sm text-slate-400">
        Ученик сможет сдать работу в режиме пробника только для назначенного варианта.
      </p>

      <form onSubmit={handleCreate} className="space-y-3 rounded-2xl border border-slate-800 bg-slate-950/50 p-4">
        <div className="grid grid-cols-2 gap-2">
          <div className="col-span-2">
            <label className="mb-1 block text-[11px] text-slate-500">Telegram ID ученика</label>
            <input
              type="number"
              value={form.studentTelegramId}
              onChange={(event) => setForm((prev) => ({ ...prev, studentTelegramId: event.target.value }))}
              placeholder="6103323186"
              className="form-control"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Предмет</label>
            <select
              value={form.subject}
              onChange={(event) => setForm((prev) => ({ ...prev, subject: event.target.value }))}
              className="form-control"
            >
              {SUBJECT_OPTIONS.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Год сборника</label>
            <select
              value={form.bookYear}
              onChange={(event) => setForm((prev) => ({ ...prev, bookYear: event.target.value }))}
              className="form-control"
            >
              {[2026, 2025].map((year) => (
                <option key={year} value={year}>{year}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Вариант</label>
            <input
              type="number"
              min={1}
              max={36}
              value={form.variantNumber}
              onChange={(event) => setForm((prev) => ({ ...prev, variantNumber: event.target.value }))}
              className="form-control"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Комментарий</label>
            <input
              type="text"
              value={form.note}
              onChange={(event) => setForm((prev) => ({ ...prev, note: event.target.value }))}
              placeholder="Необязательно"
              className="form-control"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={creating}
          className="flex w-full items-center justify-center gap-2 rounded-2xl bg-amber-500 px-4 py-3 text-sm font-semibold text-slate-950 disabled:opacity-50"
        >
          {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
          {creating ? 'Назначаем...' : 'Назначить пробник'}
        </button>

        {createError && (
          <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {createError}
          </div>
        )}

        {createSuccess && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
            {createSuccess}
          </div>
        )}
      </form>

      {loading && (
        <div className="flex min-h-[12vh] items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-amber-300" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !assignments.length && (
        <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-500">
          Активных назначений пока нет.
        </div>
      )}

      <div className="space-y-3">
        {assignments.map((item) => (
          <AssignmentListItem
            key={item.assignment_id}
            item={item}
            onCancel={handleCancel}
            cancelling={cancellingId === item.assignment_id}
          />
        ))}
      </div>
    </section>
  );
}

export default function AdminReviewPanel({ telegramId }) {
  const [filter, setFilter] = useState('pending');
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [scoreDraft, setScoreDraft] = useState({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [saveSuccess, setSaveSuccess] = useState(null);

  const loadList = useCallback(async () => {
    if (!telegramId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminSessions(telegramId, { reviewStatus: filter });
      setItems(data);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить список пробников');
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [telegramId, filter]);

  const loadDetail = useCallback(async (sessionId) => {
    if (!telegramId || !sessionId) return;
    setDetailLoading(true);
    setSaveError(null);
    setSaveSuccess(null);
    try {
      const data = await fetchAdminSessionDetail(telegramId, sessionId);
      setDetail(data);
      const draft = {};
      data.part2_submissions.forEach((submission) => {
        draft[submission.submission_id] = {
          score: submission.primary_score ?? 0,
          comment: submission.teacher_comment ?? '',
        };
      });
      setScoreDraft(draft);
    } catch (err) {
      setSaveError(err.message || 'Не удалось загрузить работу');
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, [telegramId]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedId) {
      loadDetail(selectedId);
    } else {
      setDetail(null);
      setScoreDraft({});
    }
  }, [selectedId, loadDetail]);

  const pendingCount = useMemo(
    () => items.filter((item) => item.review_status === 'pending').length,
    [items],
  );

  const handleScoreChange = (submissionId, score, primaryMax) => {
    const max = Number(primaryMax) || 0;
    const parsed = Number(score);
    const clamped = Math.max(0, Math.min(max, Number.isFinite(parsed) ? parsed : 0));
    setScoreDraft((prev) => ({
      ...prev,
      [submissionId]: {
        ...prev[submissionId],
        score: clamped,
      },
    }));
  };

  const handleCommentChange = (submissionId, comment) => {
    setScoreDraft((prev) => ({
      ...prev,
      [submissionId]: {
        ...prev[submissionId],
        comment,
      },
    }));
  };

  const handleSave = async () => {
    if (!detail || !telegramId) return;

    setSaving(true);
    setSaveError(null);
    setSaveSuccess(null);

    try {
      const scores = detail.part2_submissions.map((submission) => ({
        submission_id: submission.submission_id,
        primary_score: scoreDraft[submission.submission_id]?.score ?? 0,
        teacher_comment: scoreDraft[submission.submission_id]?.comment || null,
      }));

      const result = await scoreAdminSession(detail.session_id, {
        telegram_id: telegramId,
        scores,
        notify_student: true,
      });

      setSaveSuccess(
        result.student_notified
          ? `Проверка сохранена. Тестовый балл: ${result.test_score}. Ученик уведомлён.`
          : `Проверка сохранена. Тестовый балл: ${result.test_score}.`,
      );
      await loadDetail(detail.session_id);
      await loadList();
    } catch (err) {
      setSaveError(err.message || 'Не удалось сохранить проверку');
    } finally {
      setSaving(false);
    }
  };

  if (selectedId) {
    return (
      <div className="space-y-4 px-4 pb-28">
        <button
          type="button"
          onClick={() => setSelectedId(null)}
          className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-4 w-4" />
          К списку работ
        </button>

        {detailLoading && (
          <div className="flex min-h-[30vh] items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-violet-400" />
          </div>
        )}

        {!detailLoading && detail && (
          <SessionDetail
            detail={detail}
            scoreDraft={scoreDraft}
            onScoreChange={handleScoreChange}
            onCommentChange={handleCommentChange}
            onSave={handleSave}
            saving={saving}
            saveError={saveError}
            saveSuccess={saveSuccess}
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4 px-4 pb-28">
      <AdminLibraryPanel telegramId={telegramId} />

      <AssignmentsSection telegramId={telegramId} />

      <section className="rounded-3xl border border-violet-500/20 bg-gradient-to-br from-slate-900 to-violet-950/20 p-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-violet-300" />
          <h2 className="text-base font-semibold text-white">Проверка пробников</h2>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          Список сданных работ учеников. Откройте работу, просмотрите фото и выставьте баллы.
        </p>
      </section>

      <div className="grid grid-cols-3 gap-2 rounded-2xl border border-white/5 bg-slate-900/50 p-1">
        {FILTERS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setFilter(item.id)}
            className={`rounded-xl px-3 py-2 text-xs font-medium transition ${
              filter === item.id
                ? 'bg-violet-600 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            {item.label}
            {item.id === 'pending' && pendingCount > 0 ? ` (${pendingCount})` : ''}
          </button>
        ))}
      </div>

      {loading && (
        <div className="flex min-h-[20vh] items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-violet-400" />
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !error && !items.length && (
        <div className="rounded-3xl border border-dashed border-slate-700 p-8 text-center text-sm text-slate-500">
          Нет работ для выбранного фильтра.
        </div>
      )}

      <div className="space-y-3">
        {items.map((item) => (
          <SessionListItem key={item.session_id} item={item} onOpen={setSelectedId} />
        ))}
      </div>
    </div>
  );
}
