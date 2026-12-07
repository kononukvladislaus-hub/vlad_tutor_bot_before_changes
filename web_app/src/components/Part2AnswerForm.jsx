import { useRef, useState } from 'react';
import { Camera, CheckCircle2, Loader2, Save } from 'lucide-react';

export default function Part2AnswerForm({
  taskNumber,
  draft,
  onDraftChange,
  onSave,
  saving,
  saved,
  error,
}) {
  const fileInputRef = useRef(null);
  const [previewUrl, setPreviewUrl] = useState(null);

  const handleFileChange = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    onDraftChange({
      ...draft,
      file,
      fileName: file.name,
    });

    const reader = new FileReader();
    reader.onload = () => setPreviewUrl(reader.result);
    reader.readAsDataURL(file);
  };

  return (
    <div className="space-y-3 rounded-2xl border border-amber-500/20 bg-amber-500/5 p-4">
      <p className="text-sm font-medium text-amber-100">
        Задание №{taskNumber} · 2-я часть
      </p>
      <p className="text-xs text-slate-400">
        Опишите ход решения и/или прикрепите фото чистовика. Ответ уйдёт репетитору на проверку.
      </p>

      <textarea
        value={draft.text}
        onChange={(event) => onDraftChange({ ...draft, text: event.target.value })}
        placeholder="Текст решения (необязательно, если есть фото)..."
        rows={4}
        className="form-control"
      />

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={handleFileChange}
      />

      <button
        type="button"
        onClick={() => fileInputRef.current?.click()}
        className="flex w-full items-center justify-center gap-2 rounded-2xl border border-slate-600 bg-slate-900/80 px-4 py-3 text-sm text-slate-200"
      >
        <Camera className="h-4 w-4" />
        {draft.fileName ? `Фото: ${draft.fileName}` : 'Прикрепить фото решения'}
      </button>

      {previewUrl && (
        <img
          src={previewUrl}
          alt="Предпросмотр решения"
          className="max-h-56 w-full rounded-2xl border border-slate-700 object-contain"
        />
      )}

      <button
        type="button"
        onClick={onSave}
        disabled={saving || (!draft.text.trim() && !draft.file && !draft.attachmentUrl)}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-amber-500 to-orange-500 px-4 py-3 text-sm font-semibold text-slate-950 transition enabled:hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-40"
      >
        {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
        {saving ? 'Сохраняем...' : 'Сохранить ответ 2-й части'}
      </button>

      {saved && (
        <div className="flex items-center gap-2 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          Ответ сохранён для сдачи пробника.
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}
    </div>
  );
}
