import axios from 'axios';
import {
  AuthError,
  isAuthError,
} from './authState';
import {
  getTelegramIdFromLaunchParams,
  getTelegramInitData,
  hasNativeTelegramWebApp,
  waitForTelegramInitData,
} from '../utils/telegramWebApp';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

const api = axios.create({
  baseURL: API_BASE,
  timeout: 30_000,
  headers: {
    Accept: 'application/json',
    'Content-Type': 'application/json',
  },
});

function setRequestHeader(headers, name, value) {
  if (headers && typeof headers.set === 'function') {
    headers.set(name, value);
    return;
  }
  headers[name] = value;
}

function deleteRequestHeader(headers, name) {
  if (headers && typeof headers.delete === 'function') {
    headers.delete(name);
    return;
  }
  delete headers[name];
}

function readLiveTelegramInitData() {
  try {
    const live = window?.Telegram?.WebApp?.initData;
    if (typeof live === 'string' && live.trim()) {
      return live.trim();
    }
  } catch (_) {
    /* ignore */
  }
  return getTelegramInitData() || '';
}

/**
 * Перед каждым запросом: initData если есть, иначе tgId из URL бота (?tgId=).
 * Без подстановки чужого admin/dev_user.
 */
api.interceptors.request.use(async (config) => {
  let initData = readLiveTelegramInitData();

  // Telegram WebView уже есть, а initData ещё пуст (SDK/гидратация) — подождём.
  if (!initData && hasNativeTelegramWebApp()) {
    initData = (await waitForTelegramInitData(3000, 300)) || readLiveTelegramInitData();
  }

  const headers = config.headers ?? {};
  const urlTgId = getTelegramIdFromLaunchParams();

  deleteRequestHeader(headers, 'X-Dev-Telegram-Id');

  if (initData) {
    setRequestHeader(headers, 'X-Telegram-Init-Data', initData);
    setRequestHeader(headers, 'X-Telegram-InitData', initData);
    setRequestHeader(headers, 'Authorization', `tma ${initData}`);
    deleteRequestHeader(headers, 'X-Telegram-User-Id');

    console.log('[API] attach initData', {
      url: config.url,
      length: initData.length,
      preview: `${initData.slice(0, 48)}…`,
    });
  } else {
    deleteRequestHeader(headers, 'X-Telegram-Init-Data');
    deleteRequestHeader(headers, 'X-Telegram-InitData');

    const auth = typeof headers.get === 'function'
      ? headers.get('Authorization')
      : headers.Authorization;
    if (typeof auth === 'string' && auth.toLowerCase().startsWith('tma ')) {
      deleteRequestHeader(headers, 'Authorization');
    }

    if (urlTgId) {
      setRequestHeader(headers, 'X-Telegram-User-Id', String(urlTgId));
      console.log('[API] attach tgId from URL', { url: config.url, tgId: urlTgId });
    } else {
      deleteRequestHeader(headers, 'X-Telegram-User-Id');
      console.warn(
        '[API] нет initData и нет ?tgId= — запрос без auth headers',
        config.url,
      );
    }
  }

  config.headers = headers;
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const detail = typeof error.response.data?.detail === 'string'
        ? error.response.data.detail
        : 'Telegram init data is required';
      return Promise.reject(new AuthError('Ошибка авторизации', detail));
    }
    return Promise.reject(error);
  },
);

function getErrorMessage(error) {
  if (isAuthError(error)) {
    return error.detail || error.message || 'Ошибка авторизации';
  }
  if (error.code === 'ECONNABORTED') {
    return 'Превышено время ожидания ответа сервера';
  }
  if (error.response?.data?.detail) {
    return typeof error.response.data.detail === 'string'
      ? error.response.data.detail
      : JSON.stringify(error.response.data.detail);
  }
  return error.message || 'Не удалось выполнить запрос';
}

function raiseApiError(error) {
  if (isAuthError(error)) {
    throw error;
  }
  throw new Error(getErrorMessage(error));
}

export { AuthError, isAuthError, isAuthBlocked } from './authState';
export { useAuthBlocked } from './authState';

export async function fetchTopics(subject = 'physics') {
  try {
    const { data } = await api.get('/api/topics', {
      params: { subject },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchTasks(topicId, { subject = 'physics', limit = 50, offset = 0 } = {}) {
  try {
    const { data } = await api.get('/api/tasks', {
      params: {
        source: 'fipi',
        topic_id: topicId,
        subject,
        limit,
        offset,
      },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchBookVariants(subject, { year } = {}) {
  try {
    const params = { subject };
    if (year != null) params.year = year;
    const { data } = await api.get('/api/books/variants', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchBookTaskNumbers(subject, { year } = {}) {
  try {
    const params = { subject };
    if (year != null) params.year = year;
    const { data } = await api.get('/api/books/task_numbers', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchBookTasks({
  subject,
  variant,
  taskNumber,
  year,
  bookAuthor,
  limit = 50,
  offset = 0,
} = {}) {
  try {
    const params = {
      source: 'book',
      subject,
      limit,
      offset,
    };
    if (year != null) params.year = year;
    if (variant != null) params.variant = variant;
    if (taskNumber != null) params.task_number = taskNumber;
    if (bookAuthor) params.book_author = bookAuthor;

    const { data } = await api.get('/api/tasks', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function submitTaskAnswer(taskId, payload) {
  try {
    const { data } = await api.post(`/api/tasks/${taskId}/submit`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchTaskSolution(taskId, { studentAnswer, telegramId } = {}) {
  try {
    const params = {};
    if (studentAnswer) {
      params.student_answer = studentAnswer;
    }
    if (telegramId != null) {
      params.telegram_id = telegramId;
    }
    const { data } = await api.get(`/api/tasks/${taskId}/solution`, { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchPublicConfig() {
  try {
    const { data } = await api.get('/api/config/public');
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function reportTaskError(taskId, comment) {
  try {
    const { data } = await api.post(`/api/tasks/${taskId}/report`, {
      comment,
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchUserProfile() {
  try {
    const { data } = await api.get('/api/users/me');
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function uploadPart2Photo(sessionId, { telegramId, taskNumber, file }) {
  try {
    const formData = new FormData();
    formData.append('file', file);
    const { data } = await api.post(
      `/api/sessions/${sessionId}/part2/upload`,
      formData,
      {
        params: {
          telegram_id: telegramId,
          task_number: taskNumber,
        },
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      },
    );
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function submitForReview(sessionId, telegramId) {
  try {
    const { data } = await api.post(
      `/api/sessions/${sessionId}/submit-for-review`,
      null,
      { params: { telegram_id: telegramId } },
    );
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStatsSummary(telegramId, { days = 7 } = {}) {
  try {
    const { data } = await api.get('/api/stats/summary', {
      params: { telegram_id: telegramId, days },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function startMockExamSession(payload) {
  try {
    const { data } = await api.post('/api/sessions/mock-exam', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchMockExamAssignments(telegramId, { includeCompleted = false } = {}) {
  try {
    const params = { telegram_id: telegramId };
    if (includeCompleted) {
      params.include_completed = true;
    }
    const { data } = await api.get('/api/sessions/assignments', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminAssignments(telegramId, { studentTelegramId } = {}) {
  try {
    const params = { telegram_id: telegramId };
    if (studentTelegramId != null) {
      params.student_telegram_id = studentTelegramId;
    }
    const { data } = await api.get('/api/admin/assignments', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function createMockExamAssignment(payload) {
  try {
    const { data } = await api.post('/api/admin/assignments', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function cancelMockExamAssignment(assignmentId, telegramId) {
  try {
    const { data } = await api.delete(`/api/admin/assignments/${assignmentId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function finishMockExamSession(sessionId, telegramId) {
  try {
    const { data } = await api.post(`/api/sessions/${sessionId}/finish`, null, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function submitPart2Solution(sessionId, payload) {
  try {
    const { data } = await api.post(`/api/sessions/${sessionId}/part2`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminSessions(telegramId, { reviewStatus = 'all' } = {}) {
  try {
    const { data } = await api.get('/api/admin/sessions', {
      params: { telegram_id: telegramId, review_status: reviewStatus },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminSessionDetail(telegramId, sessionId) {
  try {
    const { data } = await api.get(`/api/admin/sessions/${sessionId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function scoreAdminSession(sessionId, payload) {
  try {
    const { data } = await api.post(`/api/admin/sessions/${sessionId}/score`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminTasks(
  telegramId,
  { subject, topic, part, usageMode, limit = 100, offset = 0 } = {},
) {
  try {
    const params = {
      telegram_id: telegramId,
      limit,
      offset,
    };
    if (subject) params.subject = subject;
    if (topic) params.topic = topic;
    if (part != null) params.part = part;
    if (usageMode) params.usage_mode = usageMode;

    const { data } = await api.get('/api/admin/tasks', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function createAdminTask({
  telegramId,
  subject,
  topic,
  number,
  text,
  part,
  usageMode,
  answer = null,
  primaryMax = null,
  solutionText = null,
  image = null,
}) {
  try {
    const formData = new FormData();
    formData.append('telegram_id', String(telegramId));
    formData.append('subject', subject);
    formData.append('topic', topic);
    formData.append('number', String(number));
    formData.append('text', text);
    formData.append('part', String(part));
    formData.append('usage_mode', usageMode);
    if (answer) formData.append('answer', answer);
    if (primaryMax != null) formData.append('primary_max', String(primaryMax));
    if (solutionText) formData.append('solution_text', solutionText);
    if (image) formData.append('image', image);

    const { data } = await api.post('/api/admin/tasks', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function deleteAdminTask(taskId, telegramId) {
  try {
    const { data } = await api.delete(`/api/admin/tasks/${taskId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function importAdminTasks({
  telegramId,
  subject,
  usageMode,
  defaultTopic,
  file,
}) {
  try {
    const formData = new FormData();
    formData.append('telegram_id', String(telegramId));
    formData.append('subject', subject);
    formData.append('usage_mode', usageMode);
    formData.append('default_topic', defaultTopic);
    formData.append('file', file);

    const { data } = await api.post('/api/admin/tasks/import', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminTemplates(telegramId, { subject, type } = {}) {
  try {
    const params = { telegram_id: telegramId };
    if (subject) params.subject = subject;
    if (type) params.template_type = type;
    const { data } = await api.get('/api/admin/templates', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function createWorkTemplate(payload) {
  try {
    const { data } = await api.post('/api/admin/templates', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function deleteWorkTemplate(templateId, telegramId) {
  try {
    const { data } = await api.delete(`/api/admin/templates/${templateId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function assignWorkTemplate(payload) {
  try {
    const { data } = await api.post('/api/admin/assignments/from-template', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminGroups(telegramId) {
  try {
    const { data } = await api.get('/api/admin/groups', {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function createStudentGroup(payload) {
  try {
    const { data } = await api.post('/api/admin/groups', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function deleteStudentGroup(groupId, telegramId) {
  try {
    const { data } = await api.delete(`/api/admin/groups/${groupId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function addGroupMember(groupId, payload) {
  try {
    const { data } = await api.post(`/api/admin/groups/${groupId}/members`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function removeGroupMember(groupId, studentTelegramId, telegramId) {
  try {
    const { data } = await api.delete(
      `/api/admin/groups/${groupId}/members/${studentTelegramId}`,
      { params: { telegram_id: telegramId } },
    );
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function extendStudentSubscription(studentTelegramId, payload) {
  try {
    const { data } = await api.post(
      `/api/admin/students/${studentTelegramId}/subscription`,
      payload,
    );
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchGroupAnalytics(groupId, telegramId) {
  try {
    const { data } = await api.get(`/api/admin/analytics/groups/${groupId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStudentAnalytics(studentId, telegramId) {
  try {
    const { data } = await api.get(`/api/admin/analytics/students/${studentId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStudentAssignments(telegramId, { includeCompleted = false } = {}) {
  try {
    const { data } = await api.get('/api/student/assignments', {
      params: {
        telegram_id: telegramId,
        include_completed: includeCompleted,
      },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStudentAssignmentDetail(telegramId, workAssignmentId) {
  try {
    const { data } = await api.get(`/api/student/assignments/${workAssignmentId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function startHomeworkAssignment(workAssignmentId) {
  try {
    const { data } = await api.post(`/api/student/assignments/${workAssignmentId}/start`);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function submitHomeworkAssignment(workAssignmentId) {
  try {
    const { data } = await api.post(`/api/student/assignments/${workAssignmentId}/submit`);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchPracticeTopics(subject = 'physics') {
  try {
    const { data } = await api.get('/api/student/practice-topics', {
      params: { subject },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchPracticeTasks({ subject, topic, ids } = {}) {
  try {
    const params = {};
    if (subject) params.subject = subject;
    if (topic) params.topic = topic;
    if (ids?.length) params.ids = ids.join(',');
    const { data } = await api.get('/api/student/practice-tasks', { params });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function submitPracticeTaskAnswer(taskId, payload) {
  try {
    const { data } = await api.post(`/api/student/practice-tasks/${taskId}/submit`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchAdminSchedule(telegramId, { includePast = true } = {}) {
  try {
    const { data } = await api.get('/api/admin/schedule', {
      params: {
        telegram_id: telegramId,
        include_past: includePast,
      },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function createScheduleEvent(payload) {
  try {
    const { data } = await api.post('/api/admin/schedule', payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function deleteScheduleEvent(eventId, telegramId) {
  try {
    const { data } = await api.delete(`/api/admin/schedule/${eventId}`, {
      params: { telegram_id: telegramId },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStudentSchedule(telegramId, { includePast = false } = {}) {
  try {
    const { data } = await api.get('/api/student/schedule', {
      params: {
        telegram_id: telegramId,
        include_past: includePast,
      },
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchStudentDirections() {
  try {
    const { data } = await api.get('/api/student/directions');
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function fetchMyGroups() {
  try {
    const { data } = await api.get('/api/student/my-groups');
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function enrollInDirection({ direction, slot = 'A' }) {
  try {
    const { data } = await api.post('/api/student/enroll', { direction, slot });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function transferDirectionGroup({ direction, target_slot }) {
  try {
    const { data } = await api.post('/api/student/transfer', { direction, target_slot });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function updateGroupWeeklySchedule(groupId, weeklySchedule) {
  try {
    const { data } = await api.put(`/api/admin/groups/${groupId}/weekly-schedule`, {
      weekly_schedule: weeklySchedule,
    });
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function updateScheduleEvent(eventId, payload) {
  try {
    const { data } = await api.patch(`/api/admin/schedule/${eventId}`, payload);
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}

export async function ensureDirectionGroups() {
  try {
    const { data } = await api.post('/api/admin/groups/ensure-directions');
    return data;
  } catch (error) {
    raiseApiError(error);
  }
}
