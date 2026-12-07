import { useEffect, useMemo, useRef, useState } from 'react';
import 'katex/dist/katex.min.css';
import { BlockMath } from 'react-katex';
import {
  CheckCircle2,
  ChevronDown,
  Flag,
  Info,
  Loader2,
  Sparkles,
  Target,
  X,
  XCircle,
} from 'lucide-react';
import { fetchTaskSolution, reportTaskError } from '../api/client';
import FipiHtmlContent from './FipiHtmlContent';
import LatexText from './LatexText';
import MarkdownSolution from './MarkdownSolution';
import { formatBookAnswerForDisplay } from '../utils/latexNormalize';

function MockTaskContent({ task }) {
  return (
    <div className="space-y-3 text-[15px] leading-relaxed text-slate-200">
      {task.image_url && (
        <img
          src={task.image_url}
          alt="Условие задачи"
          className="max-h-80 w-full rounded-xl object-contain"
        />
      )}
      {task.text && <p className="whitespace-pre-wrap">{task.text}</p>}
      {task.latex && (
        <div className="overflow-x-auto rounded-xl bg-slate-900/70 px-3 py-2">
          <BlockMath math={task.latex} />
        </div>
      )}
    </div>
  );
}

function BookTaskContent({ text }) {
  return (
    <div className="book-task-content space-y-3 text-[15px] leading-relaxed text-slate-200">
      <LatexText text={text} />
    </div>
  );
}
function FipiTaskContent({ html }) {
  return <FipiHtmlContent html={html} />;
}

function SolutionSkeleton() {
  return (
    <div className="space-y-2">
      <div className="h-4 animate-pulse rounded bg-slate-800/80" />
      <div className="h-4 w-5/6 animate-pulse rounded bg-slate-800/80" />
      <div className="h-4 w-4/6 animate-pulse rounded bg-slate-800/80" />
      <div className="h-16 animate-pulse rounded bg-slate-800/60" />
    </div>
  );
}

export default function TaskCard({
  task,
  taskIndex,
  taskCount,
  topicName,
  answer,
  telegramId,
  onAnswerChange,
  onSubmit,
  feedback,
  submitError,
  submitting,
  showSolution,
  onToggleSolution,
  hideReferenceAnswer = false,
  contentOnly = false,
}) {
  const isBookTask = task?.source_type === 'book';
  const isFipiTask = Boolean(task?.content_html) && !isBookTask;
  const usesApiSolution = isFipiTask || isBookTask;
  const hasSolution = Array.isArray(task?.solutionSteps) && task.solutionSteps.length > 0;
  const solutionLabel = usesApiSolution ? 'Разбор от ИИ' : 'Посмотреть решение';
  const [aiLoading, setAiLoading] = useState(false);
  const [aiText, setAiText] = useState('');
  const [aiError, setAiError] = useState(null);
  const [solutionCheck, setSolutionCheck] = useState(null);
  const [reportOpen, setReportOpen] = useState(false);
  const [reportComment, setReportComment] = useState('');
  const [reportSending, setReportSending] = useState(false);
  const [reportStatus, setReportStatus] = useState(null);
  const solutionCacheRef = useRef({});

  useEffect(() => {
    setAiText('');
    setAiError(null);
    setAiLoading(false);
    setSolutionCheck(null);
    setReportOpen(false);
    setReportComment('');
    setReportStatus(null);
  }, [task?.id]);

  useEffect(() => {
    if (!showSolution || !usesApiSolution || !task?.id) {
      return undefined;
    }

    const trimmedAnswer = answer.trim();
    const cacheKey = `${task.id}:${trimmedAnswer}:${telegramId ?? ''}`;
    const cached = solutionCacheRef.current[cacheKey];
    if (cached?.solution) {
      setAiText(cached.solution);
      setSolutionCheck(cached.is_correct ?? null);
      setAiError(null);
      setAiLoading(false);
      return undefined;
    }

    if (cached?.error) {
      setAiError(cached.error);
      setAiText('');
      setAiLoading(false);
      return undefined;
    }

    let cancelled = false;
    setAiLoading(true);
    setAiError(null);
    setAiText('');
    setSolutionCheck(null);

    fetchTaskSolution(task.id, {
      studentAnswer: trimmedAnswer || undefined,
      telegramId,
    })
      .then((data) => {
        if (cancelled) return;
        solutionCacheRef.current[cacheKey] = {
          solution: data.solution,
          is_correct: data.is_correct ?? null,
        };
        setAiText(data.solution);
        setSolutionCheck(data.is_correct ?? null);
        setAiError(null);
      })
      .catch((error) => {
        if (cancelled) return;
        const message = error.message || 'Не удалось получить разбор от ИИ';
        solutionCacheRef.current[cacheKey] = { error: message };
        setAiError(message);
        setAiText('');
        setSolutionCheck(null);
      })
      .finally(() => {
        if (!cancelled) {
          setAiLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [showSolution, usesApiSolution, task?.id, answer, telegramId]);

  const displayFeedback = useMemo(() => {
    if (solutionCheck === true) return 'correct';
    if (solutionCheck === false) return 'incorrect';
    return feedback;
  }, [solutionCheck, feedback]);

  const inputClassName = (() => {
    if (displayFeedback === 'correct') {
      return 'border-emerald-500 ring-2 ring-emerald-500/20';
    }
    if (displayFeedback === 'incorrect') {
      return 'border-rose-500 ring-2 ring-rose-500/20';
    }
    if (displayFeedback === 'no_reference') {
      return 'border-sky-500 ring-2 ring-sky-500/20';
    }
    return 'border-slate-700 focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20';
  })();

  // Любая задача с id (сборник / ФИПИ / авторская) — можно сообщить об ошибке.
  const canReport = task?.id != null && task.id !== '';

  async function openReportModal() {
    setReportStatus(null);
    setReportOpen(true);
  }

  async function handleReportSubmit(event) {
    event.preventDefault();
    const comment = reportComment.trim();
    if (!canReport || comment.length < 3 || reportSending) return;

    setReportSending(true);
    setReportStatus(null);
    try {
      await reportTaskError(task.id, comment);
      setReportStatus({ ok: true, text: 'Спасибо! Сообщение отправлено.' });
      setReportComment('');
      setTimeout(() => setReportOpen(false), 900);
    } catch (error) {
      setReportStatus({
        ok: false,
        text: error?.message || 'Не удалось отправить. Попробуйте позже.',
      });
    } finally {
      setReportSending(false);
    }
  }

  const reportButton = canReport ? (
    <button
      type="button"
      onClick={openReportModal}
      className="task-report-error-btn inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-600 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-500 hover:bg-slate-800 hover:text-slate-100"
      title="Сообщить об ошибке"
      data-testid="report-task-error"
      aria-label="Сообщить об ошибке"
    >
      <Flag className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      Сообщить об ошибке
    </button>
  ) : null;

  return (
    <article className="task-card">
      <div className="border-b border-white/5 px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="rounded-full bg-blue-500/15 px-3 py-1 text-xs font-medium text-blue-300">
            {topicName || task?.topic || 'Задача'}
          </span>
          <span className="text-xs text-slate-500">
            {taskIndex + 1} / {taskCount}
          </span>
        </div>
        {reportButton && (
          <div className="mt-2 flex justify-end">
            {reportButton}
          </div>
        )}
        {task?.sourceTag && (
          <p className="mt-2 text-xs text-slate-400">Сборник: {task.sourceTag}</p>
        )}
        {isBookTask && (
          <p className="mt-2 text-xs text-slate-500">
            {task.book_author === 'demidova' ? 'Демидова' : 'Ященко'} {task.book_year}
            {task.variant_number != null ? ` · вариант ${task.variant_number}` : ''}
            {task.task_number != null ? ` · №${task.task_number}` : ''}
          </p>
        )}
        {isFipiTask && (
          <p className="mt-2 text-xs text-slate-500">
            FIPI #{task.id.toString(16).toUpperCase()}
          </p>
        )}
      </div>

      <div className="space-y-4 px-4 py-4">
        {isBookTask ? (
          <BookTaskContent text={task.content_html} />
        ) : isFipiTask ? (
          <FipiTaskContent html={task.content_html} />
        ) : (
          <MockTaskContent task={task} />
        )}

        {!contentOnly && (
          <>
            <div className="task-card-answer-panel">
              <label htmlFor="answer" className="text-sm text-slate-400">
                Ваш ответ
              </label>
              <input
                id="answer"
                type="text"
                value={answer}
                onChange={(event) => onAnswerChange(event.target.value)}
                placeholder="Введите ответ..."
                className={`form-control ${inputClassName}`}
              />
            </div>

            <button
              type="button"
              onClick={onSubmit}
              disabled={submitting}
              className="btn-brand hover:opacity-95"
            >
              <Target className="h-4 w-4" />
              {submitting ? 'Проверяем...' : 'Дать ответ'}
            </button>

            {submitError && (
              <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                {submitError}
              </div>
            )}

            {displayFeedback === 'correct' && (
              <div className="flex items-center gap-2 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-emerald-300">
                <CheckCircle2 className="h-5 w-5 shrink-0" />
                <span>Верно! Отличная работа.</span>
              </div>
            )}

            {displayFeedback === 'incorrect' && (
              <div className="flex items-center gap-2 rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-rose-300">
                <XCircle className="h-5 w-5 shrink-0" />
                <span>Неверно. Попробуйте ещё раз или посмотрите разбор.</span>
              </div>
            )}

            {displayFeedback === 'no_reference' && (
              <div className="flex items-start gap-2 rounded-2xl border border-sky-500/30 bg-sky-500/10 px-4 py-3 text-sky-200">
                <Info className="mt-0.5 h-5 w-5 shrink-0" />
                <span>
                  Ответ сохранён. Нажмите „Разбор от ИИ“, чтобы проверить решение.
                </span>
              </div>
            )}

            <button
              type="button"
              onClick={onToggleSolution}
              className="flex w-full items-center justify-between rounded-2xl border border-slate-700 bg-slate-900/80 px-4 py-3 text-sm text-slate-200"
            >
              <span className="flex items-center gap-2">
                {usesApiSolution && <Sparkles className="h-4 w-4 text-violet-300" />}
                {solutionLabel}
              </span>
              <ChevronDown
                className={`h-4 w-4 transition ${showSolution ? 'rotate-180' : ''}`}
              />
            </button>

            {showSolution && (
              <div className="space-y-3 rounded-2xl border border-violet-500/20 bg-violet-500/5 p-4">
                {hasSolution ? (
                  <>
                    <p className="text-sm font-medium text-violet-200">Пошаговое решение</p>
                    {task.solutionSteps.map((step, index) => (
                      <div key={index} className="rounded-xl bg-slate-950/60 p-3">
                        <p className="mb-2 text-sm text-slate-300">
                          {index + 1}. {step.text}
                        </p>
                        {step.latex && (
                          <div className="overflow-x-auto">
                            <BlockMath math={step.latex} />
                          </div>
                        )}
                      </div>
                    ))}
                  </>
                ) : usesApiSolution ? (
                  <>
                    <p className="text-sm font-medium text-violet-200">Разбор от ИИ</p>
                    {aiLoading && <SolutionSkeleton />}
                    {!aiLoading && aiError && (
                      <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                        {aiError}
                      </div>
                    )}
                    {!aiLoading && !aiError && aiText && <MarkdownSolution text={aiText} />}
                  </>
                ) : (
                  <p className="text-sm text-slate-400">
                    Пошаговое решение для этой задачи пока недоступно.
                  </p>
                )}

                {task?.answer && !hideReferenceAnswer && (
                  <div className="text-sm text-slate-400">
                    <span>Правильный ответ: </span>
                    <span className="book-answer font-medium text-white">
                      <LatexText inline text={formatBookAnswerForDisplay(task.answer)} />
                    </span>
                  </div>
                )}

                {canReport && (
                  <div className="flex justify-end border-t border-violet-500/15 pt-3">
                    {reportButton}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>

      {reportOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-4 sm:items-center"
          role="dialog"
          aria-modal="true"
          aria-labelledby="report-error-title"
          onClick={() => !reportSending && setReportOpen(false)}
        >
          <form
            className="w-full max-w-md rounded-3xl border border-slate-700 bg-slate-950 p-4 shadow-2xl"
            onClick={(event) => event.stopPropagation()}
            onSubmit={handleReportSubmit}
          >
            <div className="mb-3 flex items-start justify-between gap-3">
              <div>
                <h3 id="report-error-title" className="text-base font-semibold text-white">
                  Сообщить об ошибке
                </h3>
                <p className="mt-1 text-xs text-slate-400">
                  {isBookTask
                    ? `Вариант ${task.variant_number ?? '—'}, задание №${task.task_number ?? '—'}, id ${task.id}`
                    : `Задача id ${task.id}`}
                </p>
              </div>
              <button
                type="button"
                className="rounded-xl p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                onClick={() => !reportSending && setReportOpen(false)}
                aria-label="Закрыть"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <textarea
              value={reportComment}
              onChange={(event) => setReportComment(event.target.value)}
              rows={5}
              maxLength={2000}
              placeholder="Опишите ошибку в условии, ключе или разборе…"
              className="w-full resize-y rounded-2xl border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 outline-none focus:border-violet-500"
              disabled={reportSending}
              required
            />

            {reportStatus && (
              <p
                className={`mt-2 text-xs ${
                  reportStatus.ok ? 'text-emerald-300' : 'text-rose-300'
                }`}
              >
                {reportStatus.text}
              </p>
            )}

            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded-2xl border border-slate-700 px-4 py-2 text-sm text-slate-300"
                onClick={() => !reportSending && setReportOpen(false)}
                disabled={reportSending}
              >
                Отмена
              </button>
              <button
                type="submit"
                className="inline-flex items-center gap-2 rounded-2xl bg-violet-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
                disabled={reportSending || reportComment.trim().length < 3}
              >
                {reportSending && <Loader2 className="h-4 w-4 animate-spin" />}
                Отправить
              </button>
            </div>
          </form>
        </div>
      )}
    </article>
  );
}
