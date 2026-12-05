// 분기 영역 관찰일지(2026-12-04 멘토 피드백) 화면의 계산. 분기마다 아이별로 표준보육과정 5영역을 한 건씩 채우고,
// 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원이 문장마다 이어지는 한 단락이다(2026-12-05 사용자 결정).
import type { Area, AreaJournalChild, AreaJournalEntry, AreaJournalInput } from '../api/v2';
import type { Range } from './journalRange';

export const AREA_JOURNAL_FLOW = '발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원';

const FORM_KEYS = ['area', 'observed_date', 'memo', 'content'] as const;

/** 관찰일 기본값: 오늘이 보고 있는 기간 안이면 오늘, 지난 기간이면 그 마지막 날, 다음 기간이면 그 첫날. */
export function defaultObservedDate(today: string, range: Range): string {
  if (today < range.from) return range.from;
  if (today > range.to) return range.to;
  return today;
}

export function emptyForm(area: Area, observedDate: string): AreaJournalInput {
  return { area, observed_date: observedDate, memo: '', content: '' };
}

export function formOf(entry: AreaJournalEntry): AreaJournalInput {
  const { area, observed_date, memo, content } = entry;
  return { area, observed_date, memo, content };
}

/** 단락이 비어 있으면 저장하지 않는다. */
export function hasContent(form: Pick<AreaJournalInput, 'content'>): boolean {
  return !!form.content.trim();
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
