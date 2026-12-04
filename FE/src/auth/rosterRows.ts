/** 첫 설정의 아이 명단 한 줄: 이름과 개월 수(문자열 그대로, 비우면 모름). */
export type RosterRow = { key: string; childId: string | null; name: string; months: string; savedMonths: string };

let nextKey = 0;
export function emptyRow(): RosterRow {
  nextKey += 1;
  return { key: 'new-' + nextKey, childId: null, name: '', months: '', savedMonths: '' };
}

const MONTHS_TAIL = /^(.*?)[\s,·]+(\d{1,3})\s*(?:개월)?\s*$/;

/** '하준 26', '하준 26개월', '하준,26'을 이름과 개월 수로 나눈다. 숫자가 없으면 줄 전체가 이름이다. */
export function splitNameAndMonths(line: string): { name: string; months: string } {
  const text = line.trim();
  const match = MONTHS_TAIL.exec(text);
  if (match && match[1].trim()) return { name: match[1].trim(), months: match[2] };
  return { name: text, months: '' };
}

/** 이름 칸에 여러 줄을 붙여 넣으면 한 줄에 한 명씩 나눈다. 한 줄이면 null. */
export function pastedRows(text: string): { name: string; months: string }[] | null {
  if (!/\r?\n/.test(text)) return null;
  return text.split(/\r?\n/).map(splitNameAndMonths).filter(row => row.name);
}

/** 개월 수 입력을 숫자로 읽는다. 비우면 null(모름), 0~120이 아니면 undefined(잘못된 값). */
export function parseMonths(text: string): number | null | undefined {
  const value = text.replace(/개월/g, '').trim();
  if (!value) return null;
  if (!/^\d{1,3}$/.test(value)) return undefined;
  const months = Number(value);
  return months <= 120 ? months : undefined;
}

/** 저장 전에 고칠 점을 한 문장으로 돌려준다. 문제가 없으면 null. */
export function rosterProblem(rows: RosterRow[]): string | null {
  const named = rows.filter(row => row.childId || row.name.trim());
  if (named.length === 0) return '아이를 한 명 이상 적어 주세요.';
  const wrong = named.find(row => parseMonths(row.months) === undefined);
  if (wrong) return `${wrong.name.trim() || '아이'}의 개월 수는 0~120 사이 숫자로 적어 주세요. 모르면 비워 두세요.`;
  const names = named.filter(row => !row.childId).map(row => row.name.trim());
  const repeated = names.find((name, index) => names.indexOf(name) !== index);
  if (repeated) return `같은 이름(${repeated})이 두 번 적혀 있어요.`;
  return null;
}
