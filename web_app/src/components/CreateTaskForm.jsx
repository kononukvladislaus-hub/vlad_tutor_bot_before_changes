import { useEffect, useMemo, useState } from 'react';
import { ImagePlus, Loader2, Plus } from 'lucide-react';
import { createAdminTask } from '../api/client';
import {
  expectedPart,
  maxKimTaskNumber,
  mockExamPrimaryMax,
  TASK_USAGE_MODE,
  usageModeHint,
} from '../utils/taskScoring';

const SUBJECT_OPTIONS = [
  { id: 'math', label: 'Математика' },
  { id: 'physics', label: 'Физика' },
];

const USAGE_OPTIONS = [
  {
    id: TASK_USAGE_MODE.PRACTICE,
    label: 'Тренировка / ДЗ',
    description: 'Считается как верно/всего',
  },
  {
    id: TASK_USAGE_MODE.MOCK_EXAM,
    label: 'Пробник',
    description: 'Официальные первичные и тестовые баллы',
  },
];

const EMPTY_FORM = {
  subject: 'physics',
  topic: '',
  number: 1,
  part: 1,
  usageMode: TASK_USAGE_MODE.PRACTICE,
  text: '',
  answer: '',
  primaryMax: '',
  solutionText: '',
  image: null,
};

export default function CreateTaskForm({ telegramId, onCreated }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [imagePreview, setImagePreview] = useState(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);

  const isMockExam = form.usageMode === TASK_USAGE_MODE.MOCK_EXAM;
  const suggestedPrimaryMax = useMemo(
    () => mockExamPrimaryMax(form.subject, form.number),
    [form.subject, form.number],
  );

  useEffect(() => {
    const nextPart = expectedPart(form.subject, form.number);
    setForm((prev) => (
      prev.part === nextPart ? prev : { ...prev, part: nextPart }
    ));
  }, [form.subject, form.number]);

  useEffect(() => {
    if (!isMockExam) return;
    setForm((prev) => ({
      ...prev,
      primaryMax: String(suggestedPrimaryMax),
    }));
  }, [isMockExam, suggestedPrimaryMax]);

  useEffect(() => {
    return () => {
      if (imagePreview) {
        URL.revokeObjectURL(imagePreview);
      }
    };
  }, [imagePreview]);

  const handleChange = (field, value) => {
    setForm((prev) => ({ ...prev, [field]: value }));
    setError(null);
    setSuccess(null);
  };

  const handleImageChange = (event) => {
    const file = event.target.files?.[0] ?? null;
    setForm((prev) => ({ ...prev, image: file }));
    setError(null);
    setSuccess(null);

    if (imagePreview) {
      URL.revokeObjectURL(imagePreview);
    }
    setImagePreview(file ? URL.createObjectURL(file) : null);
  };

  const resetForm = () => {
    if (imagePreview) {
      URL.revokeObjectURL(imagePreview);
    }
    setForm(EMPTY_FORM);
    setImagePreview(null);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!telegramId) return;

    setCreating(true);
    setError(null);
    setSuccess(null);

    try {
      await createAdminTask({
        telegramId,
        subject: form.subject,
        topic: form.topic.trim(),
        number: Number(form.number),
        part: Number(form.part),
        usageMode: form.usageMode,
        text: form.text.trim(),
        answer: form.part === 1 ? form.answer.trim() : null,
        primaryMax: isMockExam ? Number(form.primaryMax || suggestedPrimaryMax) : null,
        solutionText: form.solutionText.trim() || null,
        image: form.image,
      });

      setSuccess('Задача успешно создана');
      resetForm();
      onCreated?.();
    } catch (err) {
      setError(err.message || 'Не удалось создать задачу');
    } finally {
      setCreating(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-3 rounded-2xl border border-slate-800 bg-slate-950/50 p-4">
      <div>
        <label className="mb-1 block text-[11px] text-slate-500">Тип использования</label>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {USAGE_OPTIONS.map((option) => (
            <button
              key={option.id}
              type="button"
              onClick={() => handleChange('usageMode', option.id)}
              className={`rounded-xl border px-3 py-2 text-left transition ${
                form.usageMode === option.id
                  ? 'border-teal-500/40 bg-teal-500/10'
                  : 'border-slate-800 bg-slate-900/60 hover:border-slate-700'
              }`}
            >
              <p className="text-sm font-medium text-white">{option.label}</p>
              <p className="mt-0.5 text-[11px] text-slate-400">{option.description}</p>
            </button>
          ))}
        </div>
        <p className="mt-2 text-xs text-slate-500">{usageModeHint(form.usageMode)}</p>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Предмет</label>
          <select
            value={form.subject}
            onChange={(event) => handleChange('subject', event.target.value)}
            className="form-control"
          >
            {SUBJECT_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Номер в КИМе</label>
          <input
            type="number"
            min={1}
            max={maxKimTaskNumber(form.subject)}
            value={form.number}
            onChange={(event) => handleChange('number', event.target.value)}
            className="form-control"
          />
        </div>

        <div className="col-span-2">
          <label className="mb-1 block text-[11px] text-slate-500">Тема / кодификатор</label>
          <input
            type="text"
            value={form.topic}
            onChange={(event) => handleChange('topic', event.target.value)}
            placeholder="1.1 Механика"
            className="form-control"
          />
        </div>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Часть</label>
          <select
            value={form.part}
            onChange={(event) => handleChange('part', Number(event.target.value))}
            className="form-control"
          >
            <option value={1}>1-я часть</option>
            <option value={2}>2-я часть</option>
          </select>
        </div>

        {isMockExam ? (
          <div>
            <label className="mb-1 block text-[11px] text-slate-500">Макс. первичный балл</label>
            <input
              type="number"
              min={1}
              max={4}
              value={form.primaryMax}
              onChange={(event) => handleChange('primaryMax', event.target.value)}
              className="form-control"
            />
            <p className="mt-1 text-[11px] text-teal-300/80">
              Официально для №{form.number}: {suggestedPrimaryMax} перв.
            </p>
          </div>
        ) : (
          <div className="flex items-end">
            <div className="w-full rounded-xl border border-slate-800 bg-slate-900/60 px-3 py-2">
              <p className="text-[11px] text-slate-500">Балл за задание</p>
              <p className="text-sm font-medium text-white">1 (верно / неверно)</p>
            </div>
          </div>
        )}
      </div>

      <div>
        <label className="mb-1 block text-[11px] text-slate-500">Текст условия</label>
        <textarea
          value={form.text}
          onChange={(event) => handleChange('text', event.target.value)}
          rows={5}
          placeholder="Поддерживается markdown и формулы ($...$)"
          className="form-control min-h-[120px] resize-y"
        />
      </div>

      {form.part === 1 && (
        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Правильный ответ</label>
          <input
            type="text"
            value={form.answer}
            onChange={(event) => handleChange('answer', event.target.value)}
            placeholder="Для автопроверки 1-й части"
            className="form-control"
          />
        </div>
      )}

      <div>
        <label className="mb-1 block text-[11px] text-slate-500">Разбор (необязательно)</label>
        <textarea
          value={form.solutionText}
          onChange={(event) => handleChange('solutionText', event.target.value)}
          rows={3}
          className="form-control min-h-[80px] resize-y"
        />
      </div>

      <div>
        <label className="mb-1 block text-[11px] text-slate-500">Чертёж / схема</label>
        <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-dashed border-slate-700 bg-slate-900/40 px-3 py-3 hover:border-teal-500/30">
          <ImagePlus className="h-5 w-5 text-slate-400" />
          <span className="text-sm text-slate-300">
            {form.image ? form.image.name : 'Выберите изображение'}
          </span>
          <input
            type="file"
            accept="image/*"
            onChange={handleImageChange}
            className="hidden"
          />
        </label>
        {imagePreview && (
          <img
            src={imagePreview}
            alt="Предпросмотр"
            className="mt-2 max-h-48 w-full rounded-xl border border-slate-800 object-contain bg-black/40"
          />
        )}
      </div>

      <button
        type="submit"
        disabled={creating}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-teal-600 to-emerald-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
      >
        {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
        {creating ? 'Создаём...' : 'Создать задачу'}
      </button>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {success && (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          {success}
        </div>
      )}
    </form>
  );
}
