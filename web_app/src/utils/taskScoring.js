import { isPart1Task, PART1_LAST_TASK } from './kim';

export const TASK_USAGE_MODE = {
  MOCK_EXAM: 'mock_exam',
  PRACTICE: 'practice',
};

export const TASK_USAGE_LABELS = {
  mock_exam: 'Пробник',
  practice: 'Тренировка / ДЗ',
};

const MATH_PRIMARY_MAX = {
  ...Object.fromEntries(Array.from({ length: 12 }, (_, index) => [index + 1, 1])),
  13: 2,
  14: 3,
  15: 2,
  16: 2,
  17: 3,
  18: 4,
  19: 4,
};

const PHYSICS_PRIMARY_MAX = {
  1: 1,
  2: 1,
  3: 1,
  4: 1,
  5: 2,
  6: 2,
  7: 1,
  8: 1,
  9: 2,
  10: 2,
  11: 1,
  12: 1,
  13: 1,
  14: 2,
  15: 2,
  16: 1,
  17: 2,
  18: 2,
  19: 1,
  20: 1,
  21: 3,
  22: 2,
  23: 2,
  24: 3,
  25: 3,
  26: 4,
};

const PRIMARY_MAX_BY_SUBJECT = {
  math: MATH_PRIMARY_MAX,
  physics: PHYSICS_PRIMARY_MAX,
};

export function expectedPart(subject, taskNumber) {
  return isPart1Task(subject, taskNumber) ? 1 : 2;
}

export function mockExamPrimaryMax(subject, taskNumber) {
  const map = PRIMARY_MAX_BY_SUBJECT[subject] ?? {};
  return map[Number(taskNumber)] ?? 1;
}

export function maxKimTaskNumber(subject) {
  if (subject === 'math') return 19;
  if (subject === 'physics') return 26;
  return 30;
}

export function usageModeHint(usageMode) {
  if (usageMode === TASK_USAGE_MODE.MOCK_EXAM) {
    return 'Оценивание по официальной шкале: первичные баллы и перевод в тестовые из 100.';
  }
  return 'Оценивание: количество верных ответов из общего числа заданий (набрано/всего).';
}

export function partHint(subject) {
  const last = PART1_LAST_TASK[subject] ?? 12;
  return `Часть 1: задания 1–${last}, часть 2: далее.`;
}

export function resolvePrimaryMax({ usageMode, subject, taskNumber, primaryMax }) {
  if (usageMode === TASK_USAGE_MODE.PRACTICE) {
    return 1;
  }
  if (primaryMax != null && primaryMax !== '') {
    return Number(primaryMax);
  }
  return mockExamPrimaryMax(subject, taskNumber);
}
