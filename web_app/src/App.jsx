import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  BookOpenCheck,
  CalendarDays,
  GraduationCap,
  Loader2,
  MessageCircle,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  TrendingUp,
  Wrench,
} from 'lucide-react';
import { useTheme } from './theme/ThemeContext';
import {
  fetchBookTaskNumbers,
  fetchBookTasks,
  fetchBookVariants,
  fetchMockExamAssignments,
  fetchPracticeTasks,
  fetchPracticeTopics,
  fetchPublicConfig,
  fetchStatsSummary,
  fetchStudentAssignmentDetail,
  fetchTasks,
  fetchTopics,
  fetchUserProfile,
  finishMockExamSession,
  startHomeworkAssignment,
  startMockExamSession,
  submitForReview,
  submitPart2Solution,
  submitPracticeTaskAnswer,
  submitTaskAnswer,
  uploadPart2Photo,
} from './api/client';
import { isAuthError, resetAuthBlocked } from './api/authState';
import ErrorBoundary from './components/ErrorBoundary';
import AdminReviewPanel from './components/AdminReviewPanel';
import AdminAnalytics from './components/AdminAnalytics';
import AdminSchedulePanel from './components/AdminSchedulePanel';
import BookSelector from './components/BookSelector';
import ConstructorTab from './components/ConstructorTab';
import EnrollTab from './components/EnrollTab';
import { TaskCardSkeleton } from './components/LoadingSkeleton';
import MockExamResults from './components/MockExamResults';
import MyHomeworkTab, { HomeworkSolver } from './components/MyHomeworkTab';
import ScheduleTab from './components/ScheduleTab';
import Part2AnswerForm from './components/Part2AnswerForm';
import StatsTab from './components/StatsTab';
import TaskCard from './components/TaskCard';
import TaskPagination from './components/TaskPagination';
import TopicSelector from './components/TopicSelector';
import { BOOK_AUTHOR_BY_SUBJECT, isPart2Task } from './utils/kim';
import {
  getTelegramIdFromLaunchParams,
  getTelegramUnsafeUser,
  hapticForAnswerFeedback,
  hapticNotification,
  initTelegramWebApp,
  resolveTelegramUserForUi,
  waitForTelegramInitData,
  watchTelegramInitData,
} from './utils/telegramWebApp';

const SUBJECTS = [
  { id: 'math', label: 'Профильная математика' },
  { id: 'physics', label: 'Физика' },
];

const SOURCES = [
  { id: 'fipi', label: 'ФИПИ' },
  { id: 'collection', label: 'Сборники' },
  { id: 'author', label: 'Авторские' },
];

function getSourceOptions(subject) {
  return SOURCES.map((item) => {
    if (item.id !== 'collection') return item;
    return {
      ...item,
      label: subject === 'physics' ? 'Сборники Демидовой' : 'Сборники Ященко',
    };
  });
}

const KIM_TASK_COUNTS = {
  math: 19,
  physics: 26,
};

const BASE_TABS = [
  { id: 'practice', label: 'Нарешка', icon: BookOpen },
  { id: 'homework', label: 'Мои ДЗ', icon: BookOpenCheck },
  { id: 'enroll', label: 'Записаться на обучение', icon: GraduationCap },
  { id: 'schedule', label: 'Расписание', icon: CalendarDays },
  { id: 'stats', label: 'Статистика', icon: BarChart3 },
  { id: 'constructor', label: 'Конструктор', icon: Wrench },
];

const ADMIN_TAB = { id: 'admin', label: 'Проверка', icon: ShieldCheck };
const ADMIN_ANALYTICS_TAB = { id: 'admin-analytics', label: 'Аналитика', icon: TrendingUp };
const ADMIN_SCHEDULE_TAB = { id: 'admin-schedule', label: 'Вебинары', icon: CalendarDays };

const TASKS = {
  math: {
    fipi: [
      {
        id: 'm-fipi-1',
        topic: 'Производная',
        text: 'Найдите производную функции',
        latex: 'f(x) = x^3 - 4x + 1',
        answer: '3x^2-4',
        solutionSteps: [
          { text: 'Используем правило дифференцирования степенной функции.', latex: "(x^n)' = nx^{n-1}" },
          { text: 'Производная каждого слагаемого:', latex: "f'(x) = 3x^2 - 4" },
        ],
      },
      {
        id: 'm-fipi-2',
        topic: 'Логарифмы',
        text: 'Вычислите значение выражения',
        latex: '\\log_2 8 + \\log_2 4',
        answer: '5',
        solutionSteps: [
          { text: 'Сложим логарифмы с одинаковым основанием.', latex: '\\log_2 8 + \\log_2 4 = \\log_2(8 \\cdot 4)' },
          { text: 'Вычислим:', latex: '\\log_2 32 = 5' },
        ],
      },
    ],
    collection: [
      {
        id: 'm-yash-1',
        sourceTag: 'Ященко',
        topic: 'Тригонометрия',
        text: 'Решите уравнение',
        latex: '\\sin x = \\frac{\\sqrt{3}}{2}',
        answer: 'pi/3+2pik,2pi/3+2pik',
        solutionSteps: [
          { text: 'Значения синуса равны \\sqrt{3}/2 в стандартных точках.', latex: 'x = \\frac{\\pi}{3} + 2\\pi k' },
          { text: 'Вторая серия решений:', latex: 'x = \\frac{2\\pi}{3} + 2\\pi k,\\; k \\in \\mathbb{Z}' },
        ],
      },
      {
        id: 'm-dem-1',
        sourceTag: 'Демидова',
        topic: 'Интегралы',
        text: 'Вычислите неопределённый интеграл',
        latex: '\\int (2x + 3)\\, dx',
        answer: 'x^2+3x+c',
        solutionSteps: [
          { text: 'Интегрируем по сумме.', latex: '\\int 2x\\,dx + \\int 3\\,dx' },
          { text: 'Результат:', latex: 'x^2 + 3x + C' },
        ],
      },
    ],
    author: [
      {
        id: 'm-auth-1',
        topic: 'Параметры',
        text: 'При каких значениях параметра a уравнение имеет ровно один корень?',
        latex: 'x^2 - 2ax + a = 0',
        answer: '0,1',
        solutionSteps: [
          { text: 'Условие одного корня — дискримinant равен нулю.', latex: 'D = 4a^2 - 4a = 0' },
          { text: 'Решаем:', latex: 'a( a - 1 ) = 0 \\Rightarrow a = 0 \\text{ или } a = 1' },
        ],
      },
    ],
  },
  physics: {
    fipi: [
      {
        id: 'p-fipi-1',
        topic: 'Кинематика',
        text: 'Тело движется равномерно со скоростью v. Какой путь s оно пройдёт за время t?',
        latex: 'v = 5\\,\\text{м/с},\\; t = 12\\,\\text{с}',
        answer: '60',
        solutionSteps: [
          { text: 'Для равномерного движения:', latex: 's = v \\cdot t' },
          { text: 'Подставляем значения:', latex: 's = 5 \\cdot 12 = 60\\,\\text{м}' },
        ],
      },
    ],
    collection: [
      {
        id: 'p-yash-1',
        sourceTag: 'Ященко',
        topic: 'Законы Ньютона',
        text: 'На тело массой m действует сила F. Найдите ускорение.',
        latex: 'm = 4\\,\\text{кг},\\; F = 20\\,\\text{Н}',
        answer: '5',
        solutionSteps: [
          { text: 'Второй закон Ньютона:', latex: 'F = ma' },
          { text: 'Выражаем ускорение:', latex: 'a = \\frac{F}{m} = \\frac{20}{4} = 5\\,\\text{м/с}^2' },
        ],
      },
      {
        id: 'p-dem-1',
        sourceTag: 'Демидова',
        topic: 'Электричество',
        text: 'Найдите силу тока в цепи при известных U и R.',
        latex: 'U = 12\\,\\text{В},\\; R = 6\\,\\text{Ом}',
        answer: '2',
        solutionSteps: [
          { text: 'Закон Ома:', latex: 'I = \\frac{U}{R}' },
          { text: 'Вычисляем:', latex: 'I = \\frac{12}{6} = 2\\,\\text{А}' },
        ],
      },
    ],
    author: [
      {
        id: 'p-auth-1',
        topic: 'Энергия',
        text: 'Какова кинетическая энергия тела?',
        latex: 'm = 2\\,\\text{кг},\\; v = 3\\,\\text{м/с}',
        answer: '9',
        solutionSteps: [
          { text: 'Формула кинетической энергии:', latex: 'E_k = \\frac{mv^2}{2}' },
          { text: 'Подстановка:', latex: 'E_k = \\frac{2 \\cdot 9}{2} = 9\\,\\text{Дж}' },
        ],
      },
    ],
  },
};

function getTelegramId(user) {
  if (!user?.id) {
    throw new Error('Telegram user is not available');
  }
  return user.id;
}

function parseAssignmentDeepLink() {
  const params = new URLSearchParams(window.location.search);
  const open = params.get('open');
  if (!open) return null;

  return {
    open,
    assignmentId: params.get('assignment_id')
      ? Number(params.get('assignment_id'))
      : null,
    workAssignmentId: params.get('work_assignment_id')
      ? Number(params.get('work_assignment_id'))
      : null,
    subject: params.get('subject') || 'physics',
    bookYear: params.get('book_year') ? Number(params.get('book_year')) : 2026,
    variantNumber: params.get('variant_number')
      ? Number(params.get('variant_number'))
      : null,
  };
}

function assignmentMatchesContext(assignment, { subject, bookYear, variantNumber }) {
  if (!assignment) return false;
  return (
    assignment.subject === subject
    && assignment.book_author === BOOK_AUTHOR_BY_SUBJECT[subject]
    && assignment.book_year === bookYear
    && assignment.variant_number === variantNumber
  );
}

function isActiveMockExamAssignment(assignment) {
  return assignment.can_start_mock_exam || assignment.can_continue_mock_exam;
}

function isDecimalAnswer(value) {
  const compact = String(value ?? '').replace(/\s+/g, '');
  if (!/^[+-]?\d+[,.]\d+$/.test(compact)) {
    return false;
  }
  const body = compact.replace(/^[+-]/, '');
  const separators = body.match(/[,.]/g) || [];
  if (separators.length !== 1) {
    return false;
  }
  const [integerPart, fractionalPart] = body.split(/[,.]/);
  if (integerPart.length >= 2 && fractionalPart.length >= 2) {
    return false;
  }
  return fractionalPart.length <= 3;
}

function isSignedInteger(value) {
  return /^[+-]?\d+$/.test(String(value ?? '').replace(/\s+/g, ''));
}

function looksLikeNumericRange(value) {
  const text = String(value ?? '').trim().toLowerCase();
  if (!text) return false;
  if (/\bот\b.+\bдо\b/.test(text)) return true;
  if (/[\[(].+[;\u2026].+[\])]/.test(text)) return true;
  if (text.includes('..') || text.includes('…') || text.includes('÷')) return true;
  if (text.includes(';') && /[+-]?\d/.test(text)) return true;
  return false;
}

function splitAnswerVariants(correctAnswer) {
  const text = String(correctAnswer ?? '').trim();
  if (!text) return [];
  if (looksLikeNumericRange(text)) return [text];
  if (isDecimalAnswer(text) || isSignedInteger(text)) return [text];

  const orParts = text.split(/\s+или\s+/i).map((part) => part.trim()).filter(Boolean);
  if (orParts.length > 1) return orParts;

  if (text.includes(';')) {
    const semiParts = text.split(';').map((part) => part.trim()).filter(Boolean);
    if (
      semiParts.length > 1
      && semiParts.every((part) => isDecimalAnswer(part) || isSignedInteger(part))
    ) {
      return semiParts;
    }
  }

  if (isDecimalAnswer(text.replace(/\s+/g, ''))) {
    return [text];
  }

  return text.split(',').map((part) => part.trim()).filter(Boolean);
}

function normalizeAnswer(value) {
  const compact = String(value ?? '')
    .toLowerCase()
    .trim()
    .replace(/\s+/g, '')
    .replace(/\+c$/i, '')
    .replace(/\+с$/i, '');

  if (isDecimalAnswer(compact) || isSignedInteger(compact)) {
    return compact.replace(/,/g, '.').replace(/^\+/, '');
  }

  return compact
    .replace(/,/g, '.')
    .replace(/\+c/gi, '')
    .replace(/\+с/gi, '');
}

function answersMatch(userAnswer, correctAnswer) {
  if (correctAnswer == null || String(correctAnswer).trim() === '') {
    return false;
  }

  const normalizedUser = normalizeAnswer(userAnswer);
  const variants = splitAnswerVariants(correctAnswer)
    .map((variant) => normalizeAnswer(variant))
    .filter(Boolean);

  if (!normalizedUser || variants.length === 0) {
    return false;
  }

  if (variants.includes(normalizedUser)) {
    return true;
  }

  if (!/^[+-]?\d+(\.\d+)?$/.test(normalizedUser)) {
    return false;
  }

  const userNum = Number(normalizedUser);
  if (Number.isNaN(userNum)) {
    return false;
  }

  return variants.some((variant) => {
    if (!/^[+-]?\d+(\.\d+)?$/.test(variant)) {
      return false;
    }
    const variantNum = Number(variant);
    return !Number.isNaN(variantNum) && Math.abs(variantNum - userNum) <= 1e-9;
  });
}

function getTaskKey(task) {
  return String(task?.id ?? '');
}

function Header({ user, solvedCount }) {
  const { isDark, toggleTheme } = useTheme();
  const [authorUrl, setAuthorUrl] = useState(
    () => import.meta.env.VITE_AUTHOR_TELEGRAM_URL || 'https://t.me/Vlad_tutor',
  );
  const hasUser = Boolean(user?.id);
  const displayName = hasUser
    ? ([user.first_name, user.last_name].filter(Boolean).join(' ') || 'Ученик')
    : 'Гость';
  const avatarUrl = user?.photo_url;
  const usernameLabel = hasUser
    ? `@${user.username || 'user'}`
    : 'ожидание Telegram';

  useEffect(() => {
    let cancelled = false;
    fetchPublicConfig()
      .then((data) => {
        if (!cancelled && data?.author_telegram_url) {
          setAuthorUrl(data.author_telegram_url);
        }
      })
      .catch(() => {
        /* keep fallback */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <header className="app-header">
      <div className="mx-auto flex max-w-lg items-center gap-3 px-4 py-4">
        <div className="relative">
          {avatarUrl ? (
            <img
              src={avatarUrl}
              alt={displayName}
              className="h-12 w-12 rounded-2xl border border-violet-400/30 object-cover"
            />
          ) : (
            <div className="app-avatar-fallback">
              {displayName.charAt(0).toUpperCase()}
            </div>
          )}
          <span className="absolute -bottom-1 -right-1 rounded-full bg-violet-600 p-1">
            <Sparkles className="h-3 w-3 text-white" />
          </span>
        </div>

        <div className="min-w-0 flex-1">
          <p className="truncate text-base font-semibold text-white">{displayName}</p>
          <p className="text-sm text-slate-400">{usernameLabel}</p>
        </div>

        <a
          href={authorUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="theme-toggle shrink-0"
          aria-label="Связаться с автором"
          title="Связаться с автором"
        >
          <MessageCircle className="h-5 w-5" />
        </a>

        <button
          type="button"
          onClick={toggleTheme}
          className="theme-toggle shrink-0"
          aria-label={isDark ? 'Включить светлую тему' : 'Включить тёмную тему'}
          title={isDark ? 'Светлая тема' : 'Тёмная тема'}
        >
          {isDark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
        </button>

        <div className="rounded-2xl border border-violet-500/20 bg-violet-500/10 px-3 py-2 text-right">
          <p className="text-[11px] uppercase tracking-wide text-violet-300">Решено</p>
          <p className="text-xl font-bold text-white">{solvedCount}</p>
        </div>
      </div>
    </header>
  );
}

function TabBar({ activeTab, onChange, tabs }) {
  const gridClass =
    tabs.length >= 8 ? 'grid-cols-4'
      : tabs.length >= 6 ? 'grid-cols-3'
        : tabs.length >= 4 ? 'grid-cols-4'
          : tabs.length === 2 ? 'grid-cols-2'
            : 'grid-cols-3';

  return (
    <nav className={`mx-auto grid max-w-lg ${gridClass} gap-2 px-4 pb-3 pt-2`}>
      {tabs.map(({ id, label, icon: Icon }) => {
        const active = activeTab === id;
        return (
          <button
            key={id}
            type="button"
            onClick={() => onChange(id)}
            className={`app-tab ${active ? 'app-tab-active' : ''}`}
          >
            <Icon className="h-4 w-4" />
            {label}
          </button>
        );
      })}
    </nav>
  );
}

function SegmentedControl({ options, value, onChange }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((option) => {
        const active = value === option.id;
        return (
          <button
            key={option.id}
            type="button"
            onClick={() => onChange(option.id)}
            className={`rounded-full px-3 py-2 text-xs font-medium transition ${
              active
                ? 'bg-violet-500 text-white'
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

function PracticeTab({
  subject,
  source,
  onSubjectChange,
  onSourceChange,
  topics,
  topicsLoading,
  topicsError,
  selectedTopicId,
  onTopicSelect,
  bookViewMode,
  onBookViewModeChange,
  bookYear,
  onBookYearChange,
  bookVariants,
  bookTaskNumbers,
  bookNavLoading,
  bookNavError,
  selectedVariant,
  selectedTaskNumber,
  onVariantSelect,
  onTaskNumberSelect,
  maxTaskNumber,
  isStudent,
  variantPracticeMode,
  onVariantPracticeModeChange,
  mockExamAssignment,
  assignedVariantNumber,
  solvedVariants,
  solvedTaskNumbers,
  mockExamSession,
  mockExamFinished,
  mockExamResults,
  part2Drafts,
  part2Saved,
  part2Errors,
  part2Saving,
  onPart2DraftChange,
  onPart2Save,
  onFinishMockExam,
  finishingMockExam,
  onSubmitForReview,
  submittingForReview,
  reviewSubmitted,
  reviewError,
  tasksLoading,
  tasksError,
  task,
  taskIndex,
  taskCount,
  taskResults,
  onTaskSelect,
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
}) {
  return (
    <div className="space-y-4 px-4 pb-28">
      <section className="space-y-3 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">Предмет</p>
        <SegmentedControl options={SUBJECTS} value={subject} onChange={onSubjectChange} />
      </section>

      <section className="space-y-3 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
        <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">Источник</p>
        <SegmentedControl options={getSourceOptions(subject)} value={source} onChange={onSourceChange} />
      </section>

      {source === 'fipi' && (
        <TopicSelector
          topics={topics}
          selectedTopicId={selectedTopicId}
          onSelect={onTopicSelect}
          loading={topicsLoading}
          error={topicsError}
        />
      )}

      {source === 'collection' && (
        <BookSelector
          subject={subject}
          viewMode={bookViewMode}
          onViewModeChange={onBookViewModeChange}
          bookYear={bookYear}
          onBookYearChange={onBookYearChange}
          variants={bookVariants}
          taskNumbers={bookTaskNumbers}
          selectedVariant={selectedVariant}
          selectedTaskNumber={selectedTaskNumber}
          onVariantSelect={onVariantSelect}
          onTaskNumberSelect={onTaskNumberSelect}
          loading={bookNavLoading}
          error={bookNavError}
          maxTaskNumber={maxTaskNumber}
          isStudent={isStudent}
          variantPracticeMode={variantPracticeMode}
          onVariantPracticeModeChange={onVariantPracticeModeChange}
          mockExamAssignment={mockExamAssignment}
          assignedVariantNumber={assignedVariantNumber}
          solvedVariants={solvedVariants}
          solvedTaskNumbers={solvedTaskNumbers}
        />
      )}

      {mockExamSession && !mockExamFinished && (
        <section className="rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
          <p className="font-medium">Режим пробника активен</p>
          <p className="mt-1 text-xs text-amber-100/80">
            Вариант {mockExamSession.variant_number} · session #{mockExamSession.session_id}
          </p>
          <button
            type="button"
            onClick={onFinishMockExam}
            disabled={finishingMockExam}
            className="mt-3 w-full rounded-xl bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-50"
          >
            {finishingMockExam ? 'Подводим итог...' : 'Завершить пробник'}
          </button>
        </section>
      )}

      {mockExamFinished && mockExamResults && (
        <MockExamResults
          session={mockExamResults}
          part2SavedCount={Object.keys(part2Saved).length}
          onSubmitForReview={onSubmitForReview}
          submitting={submittingForReview}
          submitted={reviewSubmitted}
          error={reviewError}
        />
      )}

      {tasksLoading && <TaskCardSkeleton />}

      {!tasksLoading && tasksError && (
        <div className="rounded-3xl border border-rose-500/30 bg-rose-500/10 px-4 py-6 text-center text-sm text-rose-200">
          {tasksError}
        </div>
      )}

      {!tasksLoading && !tasksError && task && (
        <>
          <TaskPagination
            count={taskCount}
            currentIndex={taskIndex}
            results={taskResults}
            onSelect={onTaskSelect}
          />
          {mockExamSession
            && isPart2Task(subject, task.task_number)
            && !mockExamFinished ? (
            <>
              <TaskCard
                task={task}
                taskIndex={taskIndex}
                taskCount={taskCount}
                topicName={topicName}
                answer={answer}
                telegramId={telegramId}
                onAnswerChange={onAnswerChange}
                onSubmit={onSubmit}
                feedback={feedback}
                submitError={submitError}
                submitting={submitting}
                showSolution={showSolution}
                onToggleSolution={onToggleSolution}
                contentOnly
                hideReferenceAnswer
              />
              <Part2AnswerForm
                taskNumber={task.task_number}
                draft={part2Drafts[task.task_number] ?? { text: '', file: null, fileName: '', attachmentUrl: '' }}
                onDraftChange={(draft) => onPart2DraftChange(task.task_number, draft)}
                onSave={() => onPart2Save(task)}
                saving={part2Saving[task.task_number]}
                saved={part2Saved[task.task_number]}
                error={part2Errors[task.task_number]}
              />
            </>
          ) : (
            <TaskCard
              task={task}
              taskIndex={taskIndex}
              taskCount={taskCount}
              topicName={topicName}
              answer={answer}
              telegramId={telegramId}
              onAnswerChange={onAnswerChange}
              onSubmit={onSubmit}
              feedback={feedback}
              submitError={submitError}
              submitting={submitting}
              showSolution={showSolution}
              onToggleSolution={onToggleSolution}
              hideReferenceAnswer={Boolean(mockExamSession && isPart2Task(subject, task.task_number))}
            />
          )}
        </>
      )}

      {!tasksLoading && !tasksError && !task && (
        <div className="rounded-3xl border border-dashed border-slate-700 p-8 text-center text-slate-400">
          {source === 'fipi'
            ? 'Выберите тему ФИПИ или дождитесь загрузки задач.'
            : 'Задачи для выбранного фильтра пока не добавлены.'}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState('practice');
  const [subject, setSubject] = useState('physics');
  const [source, setSource] = useState('fipi');
  const [taskIndex, setTaskIndex] = useState(0);
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [showSolution, setShowSolution] = useState(false);
  const [statsSummary, setStatsSummary] = useState(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState(null);
  const [tgUser, setTgUser] = useState(null);
  const [webAppReady, setWebAppReady] = useState(false);
  const [customQueue, setCustomQueue] = useState(null);
  const [topics, setTopics] = useState([]);
  const [topicsLoading, setTopicsLoading] = useState(false);
  const [topicsError, setTopicsError] = useState(null);
  const [selectedTopicId, setSelectedTopicId] = useState(null);
  const [fipiTasks, setFipiTasks] = useState([]);
  const [fipiTasksLoading, setFipiTasksLoading] = useState(false);
  const [fipiTasksError, setFipiTasksError] = useState(null);
  const [bookViewMode, setBookViewMode] = useState('variants');
  const [bookYear, setBookYear] = useState(2026);
  const [bookVariants, setBookVariants] = useState([]);
  const [bookTaskNumbers, setBookTaskNumbers] = useState([]);
  const [bookNavLoading, setBookNavLoading] = useState(false);
  const [bookNavError, setBookNavError] = useState(null);
  const [selectedVariant, setSelectedVariant] = useState(null);
  const [selectedTaskNumber, setSelectedTaskNumber] = useState(null);
  const [bookTasks, setBookTasks] = useState([]);
  const [bookTasksLoading, setBookTasksLoading] = useState(false);
  const [bookTasksError, setBookTasksError] = useState(null);
  const [taskResults, setTaskResults] = useState({});
  const [taskSession, setTaskSession] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [userProfile, setUserProfile] = useState(null);
  const [mockExamAssignments, setMockExamAssignments] = useState([]);
  const [variantPracticeMode, setVariantPracticeMode] = useState('drill');
  const [mockExamSession, setMockExamSession] = useState(null);
  const [mockExamFinished, setMockExamFinished] = useState(false);
  const [mockExamResults, setMockExamResults] = useState(null);
  const [part2Drafts, setPart2Drafts] = useState({});
  const [part2Saved, setPart2Saved] = useState({});
  const [part2Errors, setPart2Errors] = useState({});
  const [part2Saving, setPart2Saving] = useState({});
  const [finishingMockExam, setFinishingMockExam] = useState(false);
  const [submittingForReview, setSubmittingForReview] = useState(false);
  const [reviewSubmitted, setReviewSubmitted] = useState(false);
  const [reviewError, setReviewError] = useState(null);
  const [authorTopics, setAuthorTopics] = useState([]);
  const [authorTopicsLoading, setAuthorTopicsLoading] = useState(false);
  const [authorTopicsError, setAuthorTopicsError] = useState(null);
  const [authorTasks, setAuthorTasks] = useState([]);
  const [authorTasksLoading, setAuthorTasksLoading] = useState(false);
  const [authorTasksError, setAuthorTasksError] = useState(null);
  const [selectedAuthorTopic, setSelectedAuthorTopic] = useState(null);
  const [homeworkAssignment, setHomeworkAssignment] = useState(null);
  const [homeworkLoading, setHomeworkLoading] = useState(false);
  const [homeworkError, setHomeworkError] = useState(null);
  const [homeworkRefreshToken, setHomeworkRefreshToken] = useState(0);
  const taskSessionRef = useRef(taskSession);
  const deepLinkHandledRef = useRef(false);
  const statsRequestRef = useRef(0);
  const mockExamStartFailedRef = useRef(null);
  const telegramUserId = tgUser?.id ?? null;

  useEffect(() => {
    if (!telegramUserId) return;

    let cancelled = false;

    async function loadProfile() {
      try {
        const profile = await fetchUserProfile();
        if (cancelled) return;
        setUserProfile(profile);
        // Обогащаем шапку данными из БД (когда вошли только по ?tgId=).
        if (profile?.telegram_id) {
          setTgUser((prev) => ({
            id: profile.telegram_id,
            username: profile.username ?? prev?.username ?? null,
            first_name: profile.first_name ?? prev?.first_name ?? null,
            last_name: profile.last_name ?? prev?.last_name ?? null,
            photo_url: profile.photo_url ?? prev?.photo_url ?? null,
          }));
        }
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setUserProfile(null);
      }
    }

    loadProfile();
    return () => {
      cancelled = true;
    };
  }, [telegramUserId]);

  useEffect(() => {
    if (!telegramUserId || !userProfile?.is_student) {
      setMockExamAssignments([]);
      return undefined;
    }

    let cancelled = false;

    async function loadAssignments() {
      try {
        const items = await fetchMockExamAssignments(telegramUserId, {
          includeCompleted: true,
        });
        if (cancelled) return;
        setMockExamAssignments(items);
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setMockExamAssignments([]);
      }
    }

    loadAssignments();
    return () => {
      cancelled = true;
    };
  }, [telegramUserId, userProfile?.is_student]);

  const refreshAssignments = useCallback(async () => {
    if (!telegramUserId || !userProfile?.is_student) {
      setMockExamAssignments([]);
      return;
    }

    try {
      const items = await fetchMockExamAssignments(telegramUserId, {
        includeCompleted: true,
      });
      setMockExamAssignments(items);
    } catch (error) {
      if (isAuthError(error)) return;
      setMockExamAssignments([]);
    }
  }, [telegramUserId, userProfile?.is_student]);

  const resetMockExamState = useCallback(() => {
    setMockExamSession(null);
    setMockExamFinished(false);
    setMockExamResults(null);
    setPart2Drafts({});
    setPart2Saved({});
    setPart2Errors({});
    setPart2Saving({});
    setReviewSubmitted(false);
    setReviewError(null);
  }, []);

  useEffect(() => {
    taskSessionRef.current = taskSession;
  }, [taskSession]);

  useEffect(() => {
    let cancelled = false;
    const stopWatchRef = { current: null };

    const applyTelegramUser = (source = 'bootstrap') => {
      const telegramUser = resolveTelegramUserForUi();
      if (!telegramUser?.id) {
        return false;
      }
      console.log(`[TG] user (${source})`, {
        id: telegramUser.id,
        username: telegramUser.username,
        fromUrl: Boolean(telegramUser.__fromUrlTgId),
        urlTgId: getTelegramIdFromLaunchParams(),
      });
      setTgUser((prev) => {
        if (prev?.id === telegramUser.id) {
          return {
            ...prev,
            ...telegramUser,
          };
        }
        return telegramUser;
      });
      return true;
    };

    async function bootstrapTelegramAuth() {
      resetAuthBlocked();

      try {
        const rawInit = window?.Telegram?.WebApp?.initData;
        console.log('[TG] window.Telegram.WebApp.initData =', rawInit);
        console.log('[TG] Telegram.WebApp present =', Boolean(window?.Telegram?.WebApp));
        console.log(
          '[TG] initData length =',
          typeof rawInit === 'string' ? rawInit.length : 0,
        );
        console.log('[TG] launch tgId =', getTelegramIdFromLaunchParams());
      } catch (error) {
        console.warn('[TG] failed to read initData at start', error);
      }

      initTelegramWebApp();

      // Несколько попыток 300мс — SDK на телефоне часто отдаёт initData с задержкой.
      await waitForTelegramInitData(3000, 300);
      if (cancelled) return;

      initTelegramWebApp();
      const gotUser = applyTelegramUser('after-wait');
      if (!gotUser) {
        console.warn(
          '[TG] нет initData и нет ?tgId= — UI как Гость',
        );
        setTgUser(null);
      }

      if (!cancelled) {
        setWebAppReady(true);
      }

      // Поздняя гидратация initData — приоритетнее URL tgId.
      if (!cancelled && !getTelegramUnsafeUser()?.id) {
        stopWatchRef.current = watchTelegramInitData(() => {
          if (cancelled) return;
          initTelegramWebApp();
          applyTelegramUser('late-watch');
        }, { intervalMs: 300, timeoutMs: 15000 });
      }
    }

    bootstrapTelegramAuth();
    return () => {
      cancelled = true;
      if (typeof stopWatchRef.current === 'function') {
        stopWatchRef.current();
        stopWatchRef.current = null;
      }
    };
  }, []);

  const resetTaskState = useCallback(() => {
    setAnswer('');
    setFeedback(null);
    setShowSolution(false);
    setSubmitError(null);
  }, []);

  const refreshStats = useCallback(async () => {
    if (!telegramUserId) return;

    const requestId = statsRequestRef.current + 1;
    statsRequestRef.current = requestId;
    setStatsLoading(true);
    setStatsError(null);
    try {
      const data = await fetchStatsSummary(telegramUserId);
      if (requestId !== statsRequestRef.current) return;
      setStatsSummary(data);
    } catch (error) {
      if (requestId !== statsRequestRef.current || isAuthError(error)) return;
      setStatsError(error.message || 'Не удалось загрузить статистику');
    } finally {
      if (requestId === statsRequestRef.current) {
        setStatsLoading(false);
      }
    }
  }, [telegramUserId]);

  useEffect(() => {
    if (!telegramUserId) return undefined;

    let cancelled = false;

    async function loadStats() {
      const requestId = statsRequestRef.current + 1;
      statsRequestRef.current = requestId;
      setStatsLoading(true);
      setStatsError(null);
      try {
        const data = await fetchStatsSummary(telegramUserId);
        if (cancelled || requestId !== statsRequestRef.current) return;
        setStatsSummary(data);
      } catch (error) {
        if (cancelled || requestId !== statsRequestRef.current || isAuthError(error)) return;
        setStatsError(error.message || 'Не удалось загрузить статистику');
      } finally {
        if (!cancelled && requestId === statsRequestRef.current) {
          setStatsLoading(false);
        }
      }
    }

    loadStats();
    return () => {
      cancelled = true;
    };
  }, [telegramUserId]);

  useEffect(() => {
    if (activeTab !== 'stats' || !telegramUserId) return;
    refreshStats();
    refreshAssignments();
    // Intentionally omit callback identities — they change often and
    // would re-trigger a request storm while the stats tab is open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, telegramUserId]);

  useEffect(() => {
    if (source !== 'fipi') {
      return undefined;
    }

    let cancelled = false;

    async function loadTopics() {
      setTopicsLoading(true);
      setTopicsError(null);
      setSelectedTopicId(null);

      try {
        const data = await fetchTopics(subject);
        if (cancelled) return;

        setTopics(data);
        const firstTopicWithTasks = data.find((topic) => topic.task_count > 0);
        setSelectedTopicId(firstTopicWithTasks?.id ?? null);
      } catch (error) {
        if (!cancelled) {
          if (isAuthError(error)) return;
          setTopicsError(error.message || 'Не удалось загрузить темы');
        }
      } finally {
        if (!cancelled) {
          setTopicsLoading(false);
        }
      }
    }

    loadTopics();

    return () => {
      cancelled = true;
    };
  }, [subject, source]);

  useEffect(() => {
    if (source !== 'author') {
      setAuthorTopics([]);
      setAuthorTasks([]);
      setSelectedAuthorTopic(null);
      return undefined;
    }

    let cancelled = false;

    async function loadAuthorTopics() {
      setAuthorTopicsLoading(true);
      setAuthorTopicsError(null);
      setSelectedTopicId(null);
      setSelectedAuthorTopic(null);

      try {
        const data = await fetchPracticeTopics(subject);
        if (cancelled) return;

        setAuthorTopics(data);
        const mapped = data.map((item, index) => ({
          id: -(index + 1),
          name: item.topic,
          task_count: item.task_count,
          authorTopicName: item.topic,
        }));
        setTopics(mapped);
        const firstTopic = mapped.find((topic) => topic.task_count > 0) ?? mapped[0] ?? null;
        setSelectedTopicId(firstTopic?.id ?? null);
        setSelectedAuthorTopic(firstTopic?.authorTopicName ?? null);
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setAuthorTopicsError(error.message || 'Не удалось загрузить авторские темы');
      } finally {
        if (!cancelled) {
          setAuthorTopicsLoading(false);
        }
      }
    }

    loadAuthorTopics();

    return () => {
      cancelled = true;
    };
  }, [subject, source]);

  useEffect(() => {
    if (source !== 'author' || !selectedAuthorTopic) {
      setAuthorTasks([]);
      setAuthorTasksLoading(false);
      return undefined;
    }

    let cancelled = false;

    async function loadAuthorTasks() {
      setAuthorTasksLoading(true);
      setAuthorTasksError(null);
      setTaskResults({});
      setTaskSession({});
      setTaskIndex(0);
      resetTaskState();

      try {
        const data = await fetchPracticeTasks({
          subject,
          topic: selectedAuthorTopic,
        });
        if (!cancelled) {
          setAuthorTasks(data);
        }
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setAuthorTasksError(error.message || 'Не удалось загрузить авторские задачи');
      } finally {
        if (!cancelled) {
          setAuthorTasksLoading(false);
        }
      }
    }

    loadAuthorTasks();

    return () => {
      cancelled = true;
    };
  }, [source, subject, selectedAuthorTopic, resetTaskState]);

  useEffect(() => {
    if (source !== 'fipi' || !selectedTopicId) {
      setFipiTasks([]);
      setFipiTasksError(null);
      setFipiTasksLoading(false);
      return undefined;
    }

    let cancelled = false;

    async function loadTasks() {
      setFipiTasksLoading(true);
      setFipiTasksError(null);

      try {
        const data = await fetchTasks(selectedTopicId, {
          subject,
          limit: 50,
          offset: 0,
        });
        if (cancelled) return;

        setFipiTasks(data.items);
        setTaskIndex(0);
        setTaskResults({});
        setTaskSession({});
        resetTaskState();
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setFipiTasks([]);
        setFipiTasksError(error.message || 'Не удалось загрузить задачи');
      } finally {
        if (!cancelled) {
          setFipiTasksLoading(false);
        }
      }
    }

    loadTasks();

    return () => {
      cancelled = true;
    };
  }, [source, subject, selectedTopicId, resetTaskState]);

  useEffect(() => {
    if (source !== 'collection') {
      setBookVariants([]);
      setBookTaskNumbers([]);
      setBookNavError(null);
      setBookNavLoading(false);
      return undefined;
    }

    let cancelled = false;

    async function loadBookNavigation() {
      setBookNavLoading(true);
      setBookNavError(null);

      try {
        const [variants, taskNumbers] = await Promise.all([
          fetchBookVariants(subject),
          fetchBookTaskNumbers(subject),
        ]);
        if (cancelled) return;

        setBookVariants(variants);
        setBookTaskNumbers(taskNumbers);
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setBookNavError(error.message || 'Не удалось загрузить навигацию сборника');
      } finally {
        if (!cancelled) {
          setBookNavLoading(false);
        }
      }
    }

    loadBookNavigation();

    return () => {
      cancelled = true;
    };
  }, [source, subject]);

  useEffect(() => {
    if (source !== 'collection' || bookNavLoading) {
      return;
    }

    const yearVariants = bookVariants.filter((item) => item.book_year === bookYear);
    const yearTaskNumbers = bookTaskNumbers.filter((item) => item.book_year === bookYear);

    if (bookViewMode === 'variants') {
      setSelectedVariant((current) => {
        if (current != null && yearVariants.some((item) => item.variant_number === current)) {
          return current;
        }
        return yearVariants[0]?.variant_number ?? null;
      });
      setSelectedTaskNumber(null);
      return;
    }

    setSelectedTaskNumber((current) => {
      if (current != null && yearTaskNumbers.some((item) => item.task_number === current)) {
        return current;
      }
      return yearTaskNumbers[0]?.task_number ?? null;
    });
    setSelectedVariant(null);
  }, [source, bookYear, bookViewMode, bookVariants, bookTaskNumbers, bookNavLoading]);

  useEffect(() => {
    if (source !== 'collection') {
      setBookTasks([]);
      setBookTasksError(null);
      setBookTasksLoading(false);
      return undefined;
    }

    const hasSelection =
      (bookViewMode === 'variants' && selectedVariant != null)
      || (bookViewMode === 'task_numbers' && selectedTaskNumber != null);

    if (!hasSelection) {
      setBookTasks([]);
      setBookTasksError(null);
      setBookTasksLoading(false);
      return undefined;
    }

    let cancelled = false;

    async function loadBookTasks() {
      setBookTasksLoading(true);
      setBookTasksError(null);

      try {
        const data = await fetchBookTasks({
          subject,
          year: bookYear,
          variant: bookViewMode === 'variants' ? selectedVariant : undefined,
          taskNumber: bookViewMode === 'task_numbers' ? selectedTaskNumber : undefined,
          limit: 50,
          offset: 0,
        });
        if (cancelled) return;

        setBookTasks(data.items);
        setTaskIndex(0);
        setTaskResults({});
        setTaskSession({});
        resetTaskState();
      } catch (error) {
        if (cancelled || isAuthError(error)) return;
        setBookTasks([]);
        setBookTasksError(error.message || 'Не удалось загрузить задачи сборника');
      } finally {
        if (!cancelled) {
          setBookTasksLoading(false);
        }
      }
    }

    loadBookTasks();

    return () => {
      cancelled = true;
    };
  }, [
    source,
    subject,
    bookYear,
    bookViewMode,
    selectedVariant,
    selectedTaskNumber,
    resetTaskState,
  ]);

  const defaultTasks = useMemo(
    () => TASKS[subject]?.[source] ?? [],
    [subject, source],
  );

  const activeTasks = useMemo(() => {
    if (customQueue) return customQueue;
    if (source === 'fipi') return fipiTasks;
    if (source === 'collection') return bookTasks;
    if (source === 'author') return authorTasks;
    return defaultTasks;
  }, [customQueue, source, fipiTasks, bookTasks, authorTasks, defaultTasks]);

  const selectedTopic = useMemo(
    () => topics.find((topic) => topic.id === selectedTopicId) ?? null,
    [topics, selectedTopicId],
  );

  const currentTopicName = useMemo(() => {
    if (source === 'collection' && activeTasks[taskIndex]) {
      const task = activeTasks[taskIndex];
      const author = task.book_author === 'demidova' ? 'Демидова' : 'Ященко';
      if (bookViewMode === 'variants') {
        return `${author} ${task.book_year} · Вариант ${task.variant_number} · №${task.task_number}`;
      }
      return `${author} ${task.book_year} · Задание №${task.task_number} · Вариант ${task.variant_number}`;
    }
    return selectedTopic?.name;
  }, [source, activeTasks, taskIndex, bookViewMode, selectedTopic]);

  const paginationResults = useMemo(
    () => activeTasks.map((item) => taskResults[getTaskKey(item)] ?? null),
    [activeTasks, taskResults],
  );

  const solvedBookTaskNumbers = useMemo(() => {
    const solved = new Set();
    for (const task of bookTasks) {
      if (taskResults[getTaskKey(task)] === 'correct' && task.task_number != null) {
        solved.add(task.task_number);
      }
    }
    return solved;
  }, [bookTasks, taskResults]);

  const solvedBookVariants = useMemo(() => {
    const byVariant = new Map();
    for (const task of bookTasks) {
      if (task.variant_number == null) continue;
      const key = getTaskKey(task);
      const status = taskResults[key];
      if (!byVariant.has(task.variant_number)) {
        byVariant.set(task.variant_number, { total: 0, correct: 0 });
      }
      const bucket = byVariant.get(task.variant_number);
      bucket.total += 1;
      if (status === 'correct') bucket.correct += 1;
    }
    const solved = new Set();
    for (const [variant, bucket] of byVariant.entries()) {
      if (bucket.total > 0 && bucket.correct === bucket.total) {
        solved.add(variant);
      }
    }
    return solved;
  }, [bookTasks, taskResults]);

  const currentTask = activeTasks[taskIndex] ?? null;

  const persistCurrentTaskSession = useCallback(() => {
    if (!currentTask) return taskSessionRef.current;

    const key = getTaskKey(currentTask);
    const nextSession = {
      ...taskSessionRef.current,
      [key]: {
        answer,
        feedback,
        showSolution,
      },
    };

    taskSessionRef.current = nextSession;
    setTaskSession(nextSession);
    return nextSession;
  }, [currentTask, answer, feedback, showSolution]);

  const handleTaskSelect = (index) => {
    if (index === taskIndex || index < 0 || index >= activeTasks.length) {
      return;
    }

    const session = persistCurrentTaskSession();
    const nextTask = activeTasks[index];
    const saved = session[getTaskKey(nextTask)];

    setTaskIndex(index);

    if (saved) {
      setAnswer(saved.answer);
      setFeedback(saved.feedback);
      setShowSolution(saved.showSolution);
      return;
    }

    resetTaskState();
  };

  const handleSubjectChange = (nextSubject) => {
    setSubject(nextSubject);
    setSelectedTopicId(null);
    setFipiTasks([]);
    setSelectedVariant(null);
    setSelectedTaskNumber(null);
    setBookTasks([]);
    setBookVariants([]);
    setBookTaskNumbers([]);
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetTaskState();
  };

  const handleSourceChange = (nextSource) => {
    setSource(nextSource);
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    setSelectedVariant(null);
    setSelectedTaskNumber(null);
    setBookTasks([]);
    resetTaskState();
  };

  const handleBookViewModeChange = (nextMode) => {
    setBookViewMode(nextMode);
    setSelectedVariant(null);
    setSelectedTaskNumber(null);
    setBookTasks([]);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    setVariantPracticeMode('drill');
    resetMockExamState();
    resetTaskState();
  };

  const handleBookYearChange = (nextYear) => {
    setBookYear(nextYear);
    setSelectedVariant(null);
    setSelectedTaskNumber(null);
    setBookTasks([]);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetMockExamState();
    resetTaskState();
  };

  const handleVariantPracticeModeChange = (nextMode) => {
    mockExamStartFailedRef.current = null;
    setVariantPracticeMode(nextMode);
    resetMockExamState();
  };

  const handleOpenAssignment = useCallback((assignment, practiceMode = 'mock_exam') => {
    setActiveTab('practice');
    setSource('collection');
    setSubject(assignment.subject);
    setBookYear(assignment.book_year);
    setBookViewMode('variants');
    setSelectedTaskNumber(null);
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetTaskState();
    resetMockExamState();
    setVariantPracticeMode(practiceMode);
    setSelectedVariant(assignment.variant_number);
  }, [resetMockExamState, resetTaskState]);

  const handleOpenHomework = useCallback(async (workAssignmentId) => {
    if (!tgUser) return;
    setHomeworkLoading(true);
    setHomeworkError(null);
    try {
      let detail = await fetchStudentAssignmentDetail(
        getTelegramId(tgUser),
        workAssignmentId,
      );
      if (detail.status === 'assigned') {
        detail = await startHomeworkAssignment(workAssignmentId);
      }
      setHomeworkAssignment(detail);
      setActiveTab('homework');
    } catch (error) {
      setHomeworkError(error.message || 'Не удалось открыть домашнее задание');
      setActiveTab('homework');
    } finally {
      setHomeworkLoading(false);
    }
  }, [tgUser]);

  useEffect(() => {
    if (!tgUser || deepLinkHandledRef.current) return;

    const link = parseAssignmentDeepLink();
    if (!link) return;

    if (link.open === 'homework') {
      setActiveTab('homework');
      if (link.workAssignmentId != null) {
        handleOpenHomework(link.workAssignmentId);
      }
      deepLinkHandledRef.current = true;
      return;
    }

    if (link.open === 'schedule') {
      setActiveTab('schedule');
      deepLinkHandledRef.current = true;
      return;
    }

    if (link.open === 'enroll' || link.open === 'learning') {
      setActiveTab('enroll');
      deepLinkHandledRef.current = true;
      return;
    }

    if (link.open !== 'mock_exam') return;

    if (link.assignmentId != null) {
      const assignment = mockExamAssignments.find(
        (item) => item.assignment_id === link.assignmentId,
      );
      if (assignment) {
        handleOpenAssignment(assignment, 'mock_exam');
        deepLinkHandledRef.current = true;
        return;
      }
    }

    if (link.variantNumber != null) {
      handleOpenAssignment(
        {
          subject: link.subject,
          book_year: link.bookYear,
          variant_number: link.variantNumber,
          book_author: BOOK_AUTHOR_BY_SUBJECT[link.subject],
        },
        'mock_exam',
      );
      deepLinkHandledRef.current = true;
    }
  }, [tgUser, mockExamAssignments, handleOpenAssignment, handleOpenHomework]);

  const handleVariantSelect = (variantNumber) => {
    mockExamStartFailedRef.current = null;
    setSelectedVariant(variantNumber);
    setSelectedTaskNumber(null);
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetMockExamState();
    resetTaskState();
  };

  const handleTaskNumberSelect = (taskNumber) => {
    setSelectedTaskNumber(taskNumber);
    setSelectedVariant(null);
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetTaskState();
  };

  const handleTopicSelect = (topicId) => {
    setSelectedTopicId(topicId);
    if (source === 'author') {
      const topic = topics.find((item) => item.id === topicId);
      setSelectedAuthorTopic(topic?.authorTopicName ?? topic?.name ?? null);
    }
    setCustomQueue(null);
    setTaskResults({});
    setTaskSession({});
    setTaskIndex(0);
    resetTaskState();
  };

  const isStudent = userProfile?.is_student ?? false;
  const isAdmin = userProfile?.is_admin ?? false;

  const subjectAssignments = useMemo(
    () => mockExamAssignments.filter((item) => item.subject === subject),
    [mockExamAssignments, subject],
  );

  const currentContextAssignment = useMemo(() => {
    if (!selectedVariant) return null;
    return subjectAssignments.find((item) => assignmentMatchesContext(item, {
      subject,
      bookYear,
      variantNumber: selectedVariant,
    })) ?? null;
  }, [subjectAssignments, subject, bookYear, selectedVariant]);

  const mockExamAssignment = useMemo(() => {
    if (!currentContextAssignment || !isActiveMockExamAssignment(currentContextAssignment)) {
      return null;
    }
    return currentContextAssignment;
  }, [currentContextAssignment]);

  const assignedVariantNumber = useMemo(() => {
    const match = subjectAssignments.find(
      (item) => item.book_year === bookYear && isActiveMockExamAssignment(item),
    );
    return match?.variant_number ?? null;
  }, [subjectAssignments, bookYear]);

  const visibleTabs = useMemo(
    () => (isAdmin
      ? [...BASE_TABS, ADMIN_TAB, ADMIN_ANALYTICS_TAB, ADMIN_SCHEDULE_TAB]
      : BASE_TABS),
    [isAdmin],
  );

  useEffect(() => {
    if (!isAdmin && (activeTab === 'admin' || activeTab === 'admin-analytics' || activeTab === 'admin-schedule')) {
      setActiveTab('practice');
    }
  }, [isAdmin, activeTab]);

  useEffect(() => {
    if (source !== 'collection' || bookViewMode !== 'variants') return;

    if (mockExamAssignment?.can_continue_mock_exam) {
      const failKey = `${subject}:${bookYear}:${selectedVariant}`;
      if (mockExamStartFailedRef.current === failKey) {
        return;
      }
      setVariantPracticeMode((current) => (
        current === 'mock_exam' ? current : 'mock_exam'
      ));
      return;
    }

    if (selectedVariant && !mockExamAssignment && variantPracticeMode === 'mock_exam') {
      setVariantPracticeMode('drill');
      resetMockExamState();
    }
  }, [
    source,
    bookViewMode,
    selectedVariant,
    subject,
    bookYear,
    mockExamAssignment,
    variantPracticeMode,
    resetMockExamState,
  ]);

  useEffect(() => {
    if (source !== 'collection' || bookViewMode !== 'variants') return undefined;
    if (!selectedVariant || variantPracticeMode !== 'mock_exam') return undefined;
    if (!isStudent || !tgUser) return undefined;

    const failKey = `${subject}:${bookYear}:${selectedVariant}`;
    if (mockExamStartFailedRef.current === failKey) {
      return undefined;
    }

    let cancelled = false;

    async function openMockExamSession() {
      try {
        const session = await startMockExamSession({
          telegram_id: getTelegramId(tgUser),
          subject,
          book_author: BOOK_AUTHOR_BY_SUBJECT[subject],
          book_year: bookYear,
          variant_number: selectedVariant,
          username: tgUser.username ?? null,
          first_name: tgUser.first_name ?? null,
          last_name: tgUser.last_name ?? null,
        });
        if (!cancelled) {
          mockExamStartFailedRef.current = null;
          setMockExamSession(session);
          setMockExamFinished(false);
          setMockExamResults(null);
          setReviewSubmitted(false);
          setReviewError(null);
        }
      } catch (error) {
        if (!cancelled) {
          mockExamStartFailedRef.current = failKey;
          setBookTasksError(error.message || 'Не удалось начать пробник');
          setVariantPracticeMode('drill');
        }
      }
    }

    openMockExamSession();

    return () => {
      cancelled = true;
    };
  }, [
    source,
    bookViewMode,
    selectedVariant,
    variantPracticeMode,
    isStudent,
    tgUser,
    subject,
    bookYear,
  ]);

  const handlePart2DraftChange = useCallback((taskNumber, draft) => {
    setPart2Drafts((prev) => ({ ...prev, [taskNumber]: draft }));
    setPart2Saved((prev) => ({ ...prev, [taskNumber]: false }));
  }, []);

  const handlePart2Save = useCallback(async (task) => {
    if (!mockExamSession?.session_id || !task) return;

    const taskNumber = task.task_number;
    const draft = part2Drafts[taskNumber] ?? {
      text: '',
      file: null,
      fileName: '',
      attachmentUrl: '',
    };

    setPart2Saving((prev) => ({ ...prev, [taskNumber]: true }));
    setPart2Errors((prev) => ({ ...prev, [taskNumber]: null }));

    try {
      let attachmentUrl = draft.attachmentUrl || null;
      if (draft.file) {
        const upload = await uploadPart2Photo(mockExamSession.session_id, {
          telegramId: getTelegramId(tgUser),
          taskNumber,
          file: draft.file,
        });
        attachmentUrl = upload.attachment_url;
      }

      await submitPart2Solution(mockExamSession.session_id, {
        telegram_id: getTelegramId(tgUser),
        task_number: taskNumber,
        answer_text: draft.text?.trim() || null,
        attachment_url: attachmentUrl,
        book_task_id: task.id,
      });

      setPart2Drafts((prev) => ({
        ...prev,
        [taskNumber]: {
          ...draft,
          attachmentUrl,
          file: null,
        },
      }));
      setPart2Saved((prev) => ({ ...prev, [taskNumber]: true }));
      setTaskResults((prev) => ({ ...prev, [getTaskKey(task)]: 'saved' }));
    } catch (error) {
      setPart2Errors((prev) => ({
        ...prev,
        [taskNumber]: error.message || 'Не удалось сохранить ответ',
      }));
    } finally {
      setPart2Saving((prev) => ({ ...prev, [taskNumber]: false }));
    }
  }, [mockExamSession, part2Drafts, tgUser]);

  const handleFinishMockExam = useCallback(async () => {
    if (!mockExamSession?.session_id) return;

    setFinishingMockExam(true);
    setReviewError(null);
    try {
      const result = await finishMockExamSession(
        mockExamSession.session_id,
        getTelegramId(tgUser),
      );
      setMockExamResults(result);
      setMockExamFinished(true);
      refreshStats();
    } catch (error) {
      setReviewError(error.message || 'Не удалось завершить пробник');
    } finally {
      setFinishingMockExam(false);
    }
  }, [mockExamSession, tgUser, refreshStats]);

  const handleSubmitForReview = useCallback(async () => {
    const sessionId = mockExamResults?.session_id ?? mockExamSession?.session_id;
    if (!sessionId) return;

    setSubmittingForReview(true);
    setReviewError(null);
    try {
      await submitForReview(sessionId, getTelegramId(tgUser));
      setReviewSubmitted(true);
      refreshStats();
    } catch (error) {
      setReviewError(error.message || 'Не удалось отправить на проверку');
    } finally {
      setSubmittingForReview(false);
    }
  }, [mockExamResults, mockExamSession, tgUser, refreshStats]);

  const applySubmitResult = useCallback((taskKey, trimmedAnswer, result) => {
    const nextFeedback = result.feedback;
    const resultKey =
      nextFeedback === 'no_reference' ? 'saved' : nextFeedback;

    setFeedback(nextFeedback);
    setSubmitError(null);
    setTaskResults((prev) => ({ ...prev, [taskKey]: resultKey }));

    const nextSession = {
      ...taskSessionRef.current,
      [taskKey]: {
        answer: trimmedAnswer,
        feedback: nextFeedback,
        showSolution,
      },
    };
    taskSessionRef.current = nextSession;
    setTaskSession(nextSession);
  }, [showSolution]);

  const handleSubmit = async () => {
    if (!currentTask || !answer.trim() || submitting) return;

    const taskKey = getTaskKey(currentTask);
    const trimmedAnswer = answer.trim();
    const isFipiTask = source === 'fipi' && Boolean(currentTask.content_html);
    const isBookApiTask = source === 'collection' && currentTask.source_type === 'book';
    const isAuthorApiTask = source === 'author' && currentTask.source_type === 'author';

    setSubmitError(null);

    if (isFipiTask || isBookApiTask || isAuthorApiTask) {
      setSubmitting(true);
      try {
        const practiceMode = mockExamSession ? 'mock_exam' : 'drill';
        const result = isAuthorApiTask
          ? await submitPracticeTaskAnswer(currentTask.id, {
            answer: trimmedAnswer,
            telegram_id: getTelegramId(tgUser),
            username: tgUser?.username ?? null,
            first_name: tgUser?.first_name ?? null,
            last_name: tgUser?.last_name ?? null,
            practice_mode: practiceMode,
            session_id: mockExamSession?.session_id ?? null,
          })
          : await submitTaskAnswer(currentTask.id, {
            answer: trimmedAnswer,
            telegram_id: getTelegramId(tgUser),
            username: tgUser?.username ?? null,
            first_name: tgUser?.first_name ?? null,
            last_name: tgUser?.last_name ?? null,
            practice_mode: practiceMode,
            session_id: mockExamSession?.session_id ?? null,
          });

        applySubmitResult(taskKey, trimmedAnswer, result);
        if (result.is_correct === true || result.is_correct === false) {
          refreshStats();
        }

        hapticForAnswerFeedback(result.feedback);

        if (result.feedback === 'correct') {
          window.setTimeout(() => {
            if (taskIndex < activeTasks.length - 1) {
              handleTaskSelect(taskIndex + 1);
            }
          }, 900);
        }
      } catch (error) {
        setSubmitError(error.message || 'Не удалось проверить ответ');
      } finally {
        setSubmitting(false);
      }
      return;
    }

    const correctAnswer = currentTask.answer;
    const hasReferenceAnswer =
      correctAnswer != null && String(correctAnswer).trim() !== '';

    if (!hasReferenceAnswer) {
      applySubmitResult(taskKey, trimmedAnswer, {
        feedback: 'no_reference',
        is_correct: null,
        auto_check: false,
      });
      hapticNotification('warning');
      return;
    }

    const isCorrect = answersMatch(trimmedAnswer, correctAnswer);
    applySubmitResult(taskKey, trimmedAnswer, {
      feedback: isCorrect ? 'correct' : 'incorrect',
      is_correct: isCorrect,
      auto_check: true,
    });

    hapticForAnswerFeedback(isCorrect ? 'correct' : 'incorrect');

    if (isCorrect) {
      window.setTimeout(() => {
        if (taskIndex < activeTasks.length - 1) {
          handleTaskSelect(taskIndex + 1);
        }
      }, 900);
    }
  };

  if (!webAppReady) {
    return (
      <div className="app-shell flex min-h-screen items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-indigo-400" />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <div className="app-shell-glow pointer-events-none fixed inset-0" />

      <div className="relative mx-auto min-h-screen max-w-lg">
        <Header user={tgUser} solvedCount={statsSummary?.drill?.total_solved ?? 0} />
        <TabBar activeTab={activeTab} onChange={setActiveTab} tabs={visibleTabs} />

        <ErrorBoundary key={activeTab}>
        {activeTab === 'practice' && (
          <PracticeTab
            subject={subject}
            source={source}
            onSubjectChange={handleSubjectChange}
            onSourceChange={handleSourceChange}
            topics={topics}
            topicsLoading={source === 'author' ? authorTopicsLoading : topicsLoading}
            topicsError={source === 'author' ? authorTopicsError : topicsError}
            selectedTopicId={selectedTopicId}
            onTopicSelect={handleTopicSelect}
            bookViewMode={bookViewMode}
            onBookViewModeChange={handleBookViewModeChange}
            bookYear={bookYear}
            onBookYearChange={handleBookYearChange}
            bookVariants={bookVariants}
            bookTaskNumbers={bookTaskNumbers}
            bookNavLoading={bookNavLoading}
            bookNavError={bookNavError}
            selectedVariant={selectedVariant}
            selectedTaskNumber={selectedTaskNumber}
            onVariantSelect={handleVariantSelect}
            onTaskNumberSelect={handleTaskNumberSelect}
            maxTaskNumber={KIM_TASK_COUNTS[subject]}
            isStudent={isStudent}
            variantPracticeMode={variantPracticeMode}
            onVariantPracticeModeChange={handleVariantPracticeModeChange}
            mockExamAssignment={mockExamAssignment}
            assignedVariantNumber={assignedVariantNumber}
            solvedVariants={solvedBookVariants}
            solvedTaskNumbers={solvedBookTaskNumbers}
            mockExamSession={mockExamSession}
            mockExamFinished={mockExamFinished}
            mockExamResults={mockExamResults}
            part2Drafts={part2Drafts}
            part2Saved={part2Saved}
            part2Errors={part2Errors}
            part2Saving={part2Saving}
            onPart2DraftChange={handlePart2DraftChange}
            onPart2Save={handlePart2Save}
            onFinishMockExam={handleFinishMockExam}
            finishingMockExam={finishingMockExam}
            onSubmitForReview={handleSubmitForReview}
            submittingForReview={submittingForReview}
            reviewSubmitted={reviewSubmitted}
            reviewError={reviewError}
            tasksLoading={
              (source === 'fipi' && fipiTasksLoading)
              || (source === 'collection' && bookTasksLoading)
              || (source === 'author' && authorTasksLoading)
            }
            tasksError={
              source === 'fipi'
                ? fipiTasksError
                : source === 'collection'
                  ? bookTasksError
                  : source === 'author'
                    ? authorTasksError
                    : null
            }
            task={currentTask}
            taskIndex={taskIndex}
            taskCount={activeTasks.length}
            taskResults={paginationResults}
            onTaskSelect={handleTaskSelect}
            topicName={currentTopicName}
            answer={answer}
            telegramId={tgUser?.id ?? null}
            onAnswerChange={setAnswer}
            onSubmit={handleSubmit}
            feedback={feedback}
            submitError={submitError}
            submitting={submitting}
            showSolution={showSolution}
            onToggleSolution={() => setShowSolution((value) => !value)}
          />
        )}

        {activeTab === 'homework' && (
          homeworkAssignment ? (
            <HomeworkSolver
              assignment={homeworkAssignment}
              telegramId={getTelegramId(tgUser)}
              tgUser={tgUser}
              onBack={() => {
                setHomeworkAssignment(null);
                setHomeworkRefreshToken((value) => value + 1);
              }}
              onSubmitted={(updated) => {
                setHomeworkAssignment(updated);
                if (updated.status === 'submitted' || updated.status === 'completed') {
                  setHomeworkRefreshToken((value) => value + 1);
                }
              }}
            />
          ) : (
            <MyHomeworkTab
              telegramId={getTelegramId(tgUser)}
              refreshToken={homeworkRefreshToken}
              onOpenHomework={handleOpenHomework}
              onOpenMockExam={(item) => {
                handleOpenAssignment(
                  {
                    subject: item.subject,
                    book_year: item.book_year,
                    variant_number: item.variant_number,
                    book_author: item.book_author,
                  },
                  'mock_exam',
                );
                setActiveTab('practice');
              }}
            />
          )
        )}

        {homeworkLoading && activeTab === 'homework' && !homeworkAssignment && (
          <div className="flex min-h-[20vh] items-center justify-center px-4 pb-28">
            <Loader2 className="h-6 w-6 animate-spin text-sky-400" />
          </div>
        )}

        {homeworkError && activeTab === 'homework' && !homeworkAssignment && (
          <div className="px-4 pb-28">
            <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {homeworkError}
            </div>
          </div>
        )}

        {activeTab === 'stats' && (
          <StatsTab
            summary={statsSummary}
            assignments={mockExamAssignments}
            loading={statsLoading}
            error={statsError}
            onRefresh={() => {
              refreshStats();
              refreshAssignments();
            }}
            onOpenAssignment={handleOpenAssignment}
          />
        )}

        {activeTab === 'enroll' && <EnrollTab />}

        {activeTab === 'admin' && isAdmin && (
          <AdminReviewPanel telegramId={getTelegramId(tgUser)} />
        )}

        {activeTab === 'admin-analytics' && isAdmin && (
          <div className="px-4 pb-28">
            <AdminAnalytics telegramId={getTelegramId(tgUser)} />
          </div>
        )}

        {activeTab === 'admin-schedule' && isAdmin && (
          <div className="px-4 pb-28">
            <AdminSchedulePanel telegramId={getTelegramId(tgUser)} />
          </div>
        )}

        {activeTab === 'schedule' && (
          <ScheduleTab telegramId={getTelegramId(tgUser)} />
        )}

        {activeTab === 'constructor' && (
          <ConstructorTab
            subject={subject}
            onSubjectChange={handleSubjectChange}
            tgUser={tgUser}
            telegramId={tgUser?.id ?? null}
            onStatsRefresh={refreshStats}
          />
        )}
        </ErrorBoundary>
      </div>
    </div>
  );
}
