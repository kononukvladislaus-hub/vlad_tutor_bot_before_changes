export const PART1_LAST_TASK = {
  math: 12,
  physics: 20,
};

export function isPart1Task(subject, taskNumber) {
  const last = PART1_LAST_TASK[subject] ?? 12;
  return Number(taskNumber) <= last;
}

export function isPart2Task(subject, taskNumber) {
  return !isPart1Task(subject, taskNumber);
}

export const BOOK_AUTHOR_BY_SUBJECT = {
  math: 'yashchenko',
  physics: 'demidova',
};
