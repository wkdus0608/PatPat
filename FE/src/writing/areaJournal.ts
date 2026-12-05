// 분기 영역 관찰일지(2026-12-04 멘토 피드백) 화면의 계산. 분기마다 아이별로 표준보육과정 5영역을 한 건씩 채우고,
// 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원 순서다.
import type { Area, AreaJournalChild, AreaJournalEntry, AreaJournalInput, AreaJournalParts } from '../api/v2';
import type { Range } from './journalRange';

export const AREA_JOURNAL_PARTS: readonly { key: keyof AreaJournalParts; label: string; placeholder: string }[] = [
  { key: 'development', label: '1. 발달 수준', placeholder: '아이 개월 수에 맞춰 이 영역에서 보이는 발달 수준' },
  { key: 'support', label: '2. 교사의 지원', placeholder: '마련한 놀잇감·환경, 건넨 말, 함께한 활동' },
  { key: 'reaction', label: '3. 아이의 반응', placeholder: '지원에 대한 아이의 행동·말·표정' },
  { key: 'plan', label: '4. 앞으로의 지원', placeholder: '반응에 이어 앞으로 해 줄 지원' },
];

const FORM_KEYS = ['area', 'observed_date', 'memo', 'development', 'support', 'reaction', 'plan'] as const;

/** 관찰일 기본값: 오늘이 보고 있는 기간 안이면 오늘, 지난 기간이면 그 마지막 날, 다음 기간이면 그 첫날. */
export function defaultObservedDate(today: string, range: Range): string {
  if (today < range.from) return range.from;
  if (today > range.to) return range.to;
  return today;
}

export function emptyForm(area: Area, observedDate: string): AreaJournalInput {
  return { area, observed_date: observedDate, memo: '', development: '', support: '', reaction: '', plan: '' };
}

export function formOf(entry: AreaJournalEntry): AreaJournalInput {
  const { area, observed_date, memo, development, support, reaction, plan } = entry;
  return { area, observed_date, memo, development, support, reaction, plan };
}

/** 비어 있는 부분의 이름(번호 없이). 네 부분이 모두 있어야 저장한다. */
export function missingParts(form: AreaJournalParts): string[] {
  return AREA_JOURNAL_PARTS.filter(part => !form[part.key].trim()).map(part => part.label.replace(/^\d+\.\s*/, ''));
}

/** 수정할 때 보낼, 처음 연 뒤 바뀐 칸만. */
export function changedFields(entry: AreaJournalEntry, form: AreaJournalInput): Partial<AreaJournalInput> {
  return Object.fromEntries(FORM_KEYS.filter(key => form[key] !== entry[key]).map(key => [key, form[key]]));
}

export function isDirty(initial: AreaJournalInput, form: AreaJournalInput): boolean {
  return FORM_KEYS.some(key => initial[key] !== form[key]);
}

/** 이 영역에서 기간 안에 가장 최근에 쓴 관찰일지. 없으면 null(새로 쓴다). */
export function latestEntry(child: AreaJournalChild, area: Area): AreaJournalEntry | null {
  let latest: AreaJournalEntry | null = null;
  for (const entry of child.entries) {
    if (entry.area === area && (!latest || entry.observed_date >= latest.observed_date)) latest = entry;
  }
  return latest;
}

export function ageLabel(months: number | null): string {
  return months == null ? '개월 수 없음' : months + '개월';
}

export function ageHint(months: number | null): string {
  return months == null
    ? '개월 수가 없어 반 연령에 맞춰 써요. 설정에서 아이 개월 수를 넣으면 발달 수준이 더 정확해져요.'
    : '지금 ' + months + '개월이에요. 관찰일 기준 개월 수에 맞춰 발달 수준을 추정해 써요.';
}

/** 반 전체에서 채운 칸 수. 아이 6명이면 분기에 30칸. */
export function progressText(children: AreaJournalChild[], areaCount: number): string {
  const filled = children.reduce((sum, child) => sum + child.filled_areas.length, 0);
  return `${filled}/${children.length * areaCount}칸 채움`;
}
