// 분기 영역 관찰일지(2026-12-04 멘토 피드백) 화면의 계산. 분기마다 아이별로 표준보육과정 5영역을 한 건씩 채우고,
// 한 건은 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원이 문장마다 이어지는 한 단락이다(2026-12-05 사용자 결정).
// 2026-12-07 사용자 요청: 교사가 영역·관찰일·메모를 고르지 않고, 확정한 알림장에서 AI가 골라 쓴다. 메모로 쓰는 길은 수동 작성이다.
import type { Area, AreaJournalChild, AreaJournalEntry, AreaJournalInput, Job } from '../api/v2';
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

/** 아직 쓰지 않은 영역(5영역 순서). 쓴 영역은 눌러도 새로 쓰지 않는다. */
export function remainingAreas(child: Pick<AreaJournalChild, 'filled_areas'>, areas: readonly Area[]): Area[] {
  return areas.filter(area => !child.filled_areas.includes(area));
}

/** 적은 관찰일지: 5영역 순서, 같은 영역은 날짜순. */
export function writtenEntries(child: Pick<AreaJournalChild, 'entries'>, areas: readonly Area[]): AreaJournalEntry[] {
  const order = (area: Area) => areas.indexOf(area);
  return [...child.entries].sort((a, b) => order(a.area) - order(b.area) || a.observed_date.localeCompare(b.observed_date));
}

/** '2026-11-04' → '11/04' */
export function shortDate(date: string): string {
  const [, month, day] = date.split('-');
  return month && day ? `${month}/${day}` : date;
}

/** 목록에 보여 줄 한 줄 미리보기. */
export function snippet(text: string, max = 56): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  return flat.length > max ? flat.slice(0, max).trimEnd() + '…' : flat;
}

/** '관찰일지 작성하기'를 누를 수 없는 까닭. 누를 수 있으면 null. */
export function autoBlockedReason(child: Pick<AreaJournalChild, 'notice_count'>, remaining: readonly Area[]): string | null {
  if (!remaining.length) return '5영역을 모두 채웠어요.';
  if (child.notice_count === 0) return '이 기간에 확정한 알림장이 없어요. 알림장을 확정하면 거기서 골라 쓰고, 아니면 아래에서 수동으로 작성해요.';
  return null;
}

/** 영역을 눌렀을 때만 칩 아래에 보이는 안내. 누르지 않으면 AI가 알아서 고르므로 카드마다 되풀이해 적지 않는다(위쪽 안내 한 번). */
export function autoHint(chosen: Area | null): string | null {
  return chosen ? `'${chosen}' 영역을 채울 내용을 골라 써요. 다시 누르면 선택이 풀려요.` : null;
}

export interface AutoDraft { form: AreaJournalInput; sourceNoticeId: string | null; ageMonths: number | null }

/** 알림장에서 골라 쓴 초안(작업 결과)을 저장할 수 있는 모양으로. 영역·날짜·글 가운데 빠진 것이 있으면 null. */
export function autoDraftOf(result: Job['result']): AutoDraft | null {
  if (!result?.area || !result.observed_date || !result.content?.trim()) return null;
  return {
    form: { area: result.area, observed_date: result.observed_date, memo: result.memo ?? '', content: result.content },
    sourceNoticeId: result.source_notice_id ?? null,
    ageMonths: result.age_months ?? null,
  };
}

/** 수동 작성의 첫 영역: 아직 쓰지 않은 영역 가운데 첫째(모두 썼으면 첫 영역). */
export function firstEmptyArea(child: Pick<AreaJournalChild, 'filled_areas'>, areas: readonly Area[]): Area {
  return remainingAreas(child, areas)[0] ?? areas[0];
}

// 2026-12-08 사용자 요청: 알림장에 그 영역으로 쓸 내용이 없으면 억지로 쓰지 않고 알려 준 뒤, 직접 쓸지 채워 쓸지 고르게 한다.
export const NO_OTHER_FIT = '다른 알림장에는 쓸 내용이 없어요. 지금 초안은 그대로 있어요.';
export const FORCED_DRAFT_NOTE = '알림장에 이 영역과 이어지는 내용이 없어 채워 쓴 초안이에요. 실제로 있었던 일인지 확인한 뒤 저장해 주세요.';

/** 작업 결과가 '맞는 내용 없음'이면 그 영역들, 아니면 null. */
export function noFitAreas(result: Job['result']): Area[] | null {
  return result?.fits === false && result.areas?.length ? result.areas : null;
}

export function noFitMessage(areas: readonly Area[]): string {
  return areas.length === 1
    ? `이 기간 알림장에는 '${areas[0]}' 영역으로 쓸 내용이 없어요.`
    : `이 기간 알림장에는 남은 영역(${areas.join(', ')})으로 쓸 내용이 없어요.`;
}
