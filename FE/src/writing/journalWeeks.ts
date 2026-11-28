/** The 관찰일지 keeps one or two records a week; every other confirmed day is a candidate. */
export const WEEKLY_LIMIT = 2;

/** Monday of the week of a YYYY-MM-DD date (the server's week_start). */
export function weekStart(date: string): string {
  const [year, month, day] = date.split('-').map(Number);
  const value = new Date(Date.UTC(year, month - 1, day));
  value.setUTCDate(value.getUTCDate() - ((value.getUTCDay() + 6) % 7));
  return value.toISOString().slice(0, 10);
}

export function weekLabel(start: string): string {
  const [, month, day] = start.split('-').map(Number);
  return month + '월 ' + day + '일 주';
}

/** Dates in order, grouped by week in order. */
export function groupWeeks(dates: Iterable<string>): [string, string[]][] {
  const weeks = new Map<string, string[]>();
  for (const date of Array.from(new Set(dates)).sort()) {
    const start = weekStart(date);
    const group = weeks.get(start);
    if (group) group.push(date);
    else weeks.set(start, [date]);
  }
  return Array.from(weeks);
}

/** The week's records after the teacher turns one date on or off, or why that cannot be done. */
export function togglePick(selected: readonly string[], date: string, on: boolean): { dates: string[] } | { error: string } {
  const current = selected.filter(value => value !== date);
  if (!on) {
    return current.length > 0 ? { dates: current }
      : { error: '한 주에 관찰일지 1개는 남겨야 해요. 다른 날을 먼저 넣어 주세요.' };
  }
  if (current.length >= WEEKLY_LIMIT) {
    return { error: '한 주에 관찰일지는 ' + WEEKLY_LIMIT + '개까지예요. 넣은 날 하나를 먼저 빼 주세요.' };
  }
  return { dates: [...current, date].sort() };
}
