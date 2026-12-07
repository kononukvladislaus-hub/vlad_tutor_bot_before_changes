import { useState } from 'react';
import { FileUp, Loader2 } from 'lucide-react';
import { importAdminTasks } from '../api/client';
import { TASK_USAGE_LABELS, TASK_USAGE_MODE } from '../utils/taskScoring';

const SUBJECT_OPTIONS = [
  { id: 'physics', label: 'Физика' },
  { id: 'math', label: 'Математика' },
];

const USAGE_OPTIONS = [
  { id: TASK_USAGE_MODE.PRACTICE, label: TASK_USAGE_LABELS.practice },
  { id: TASK_USAGE_MODE.MOCK_EXAM, label: TASK_USAGE_LABELS.mock_exam },
];

export default function ImportTasksForm({ telegramId, onImported }) {
  const [subject, setSubject] = useState('physics');
  const [usageMode, setUsageMode] = useState(TASK_USAGE_MODE.PRACTICE);
  const [defaultTopic, setDefaultTopic] = useState('Импорт');
  const [file, setFile] = useState(null);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!telegramId || !file) return;

    setImporting(true);
    setError(null);
    setResult(null);

    try {
      const data = await importAdminTasks({
        telegramId,
        subject,
        usageMode,
        defaultTopic: defaultTopic.trim() || 'Импорт',
        file,
      });
      setResult(data);
      setFile(null);
      event.target.reset();
      onImported?.(data);
    } catch (err) {
      setError(err.message || 'Не удалось импортировать задачи');
    } finally {
      setImporting(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-3 rounded-2xl border border-sky-500/20 bg-sky-500/5 p-4"
    >
      <div>
        <h3 className="text-sm font-semibold text-white">Импорт из файла</h3>
        <p className="mt-1 text-xs text-slate-400">
          Поддерживаются .docx, .json и .jsonl. Для Word используйте блоки
          «Тема: …», «Задание 1», «Ответ: …», «Разбор: …».
        </p>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Предмет по умолчанию</label>
          <select
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            className="form-control"
          >
            {SUBJECT_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-[11px] text-slate-500">Режим использования</label>
          <select
            value={usageMode}
            onChange={(event) => setUsageMode(event.target.value)}
            className="form-control"
          >
            {USAGE_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>
        </div>

        <div className="col-span-2">
          <label className="mb-1 block text-[11px] text-slate-500">Тема по умолчанию</label>
          <input
            type="text"
            value={defaultTopic}
            onChange={(event) => setDefaultTopic(event.target.value)}
            placeholder="1.1 Механика"
            className="form-control"
          />
        </div>

        <div className="col-span-2">
          <label className="mb-1 block text-[11px] text-slate-500">Файл</label>
          <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-dashed border-slate-700 bg-slate-900/40 px-3 py-3 hover:border-sky-500/30">
            <FileUp className="h-5 w-5 text-slate-400" />
            <span className="text-sm text-slate-300">
              {file ? file.name : 'Выберите .docx, .json или .jsonl'}
            </span>
            <input
              type="file"
              accept=".docx,.json,.jsonl,application/json,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className="hidden"
            />
          </label>
        </div>
      </div>

      <button
        type="submit"
        disabled={importing || !file}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-sky-600 to-blue-600 px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
      >
        {importing ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
        {importing ? 'Импортируем...' : 'Импортировать задачи'}
      </button>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-2 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100">
          <p>
            Импорт завершён: <b>{result.imported_count}</b> из {result.total_parsed} задач
            добавлено в базу.
          </p>
          {result.failed_count > 0 && (
            <p className="text-amber-200">
              Не удалось импортировать: {result.failed_count}
            </p>
          )}
          {result.errors?.length > 0 && (
            <ul className="mt-2 space-y-1 text-xs text-amber-100/90">
              {result.errors.map((item, index) => (
                <li key={`${item.task_number}-${index}`}>
                  №{item.task_number ?? '—'}
                  {item.line ? ` (стр. ${item.line})` : ''}: {item.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </form>
  );
}
