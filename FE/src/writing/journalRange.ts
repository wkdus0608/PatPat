// 관찰일지 기간을 한 번에 고르는 버튼(이번 주, 이번 달)과 분기 영역 관찰일지의 분기(달력 기준) 날짜 계산.
export type Range = { from: string; to: string };

const toDate = (value: string) => new Date(value + 'T00:00:00Z');
const iso = (date: Date) => date.toISOString().slice(0, 10);

function shift(value: string, days: number) {
  const date = toDate(value);
  date.setUTCDate(date.getUTCDate() + days);
  return iso(date);
}

/** today가 든 주의 월요일부터 일요일까지. */
export function weekRange(today: string): Range {
  const from = shift(today, -((toDate(today).getUTCDay() + 6) % 7));
  return { from, to: shift(from, 6) };
}

/** today가 든 달의 1일부터 말일까지. */
export function monthRange(today: string): Range {
  const date = toDate(today);
  const from = iso(new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1)));
  const to = iso(new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)));
  return { from, to };
}

/** today가 든 분기(1~3월, 4~6월, 7~9월, 10~12월)의 첫날부터 마지막 날까지. 2026-12-04 사용자 결정: 달력 기준. */
export function quarterRange(today: string): Range {
  const date = toDate(today);
  const first = Math.floor(date.getUTCMonth() / 3) * 3;
  return {
    from: iso(new Date(Date.UTC(date.getUTCFullYear(), first, 1))),
    to: iso(new Date(Date.UTC(date.getUTCFullYear(), first + 3, 0))),
  };
}

/** from이 든 분기에서 count 분기만큼 앞(음수)이나 뒤로 옮긴 분기. */
export function shiftQuarter(from: string, count: number): Range {
  const date = toDate(from);
  const first = Math.floor(date.getUTCMonth() / 3) * 3 + count * 3;
  return quarterRange(iso(new Date(Date.UTC(date.getUTCFullYear(), first, 1))));
}

/** '2026년 4분기 (10~12월)'. 화면에서 달력 분기가 아니게 바꾼 기간은 날짜 그대로 보여 준다. */
export function quarterLabel(range: Range): string {
  const quarter = quarterRange(range.from);
  if (quarter.from !== range.from || quarter.to !== range.to) return range.from + ' ~ ' + range.to;
  const date = toDate(range.from);
  const month = date.getUTCMonth();
  return `${date.getUTCFullYear()}년 ${month / 3 + 1}분기 (${month + 1}~${month + 3}월)`;
}
