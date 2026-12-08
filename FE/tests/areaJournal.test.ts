// 분기 영역 관찰일지(2026-12-04 멘토 피드백, 사용자 결정: 분기는 달력 기준이고 화면에서 바꿀 수 있음). 가상 이름만 쓴다.
// 2026-12-05 사용자 결정: 한 건은 이어지는 한 단락(content)이다. 2026-12-08 사용자 지시(멘토 피드백)로 순서를
// 발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원에서 관찰한 행동 → 교사의 지원 → 평가 → 추후 계획으로 바꿨다.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createV2Api, type AreaJournalChild, type AreaJournalEntry } from '../src/api/v2';
import {
  AREA_JOURNAL_FLOW, ageHint, ageLabel, autoBlockedReason, autoDraftOf, autoHint, changedFields, defaultObservedDate, emptyForm,
  firstEmptyArea, formOf, hasContent, isDirty, latestEntry, progressText, remainingAreas, shortDate, snippet, writtenEntries,
  noFitAreas, noFitMessage,
} from '../src/writing/areaJournal';
import { OBSERVATION_AREAS } from '../src/api/v2';
import { quarterLabel, quarterRange, shiftQuarter } from '../src/writing/journalRange';

const first = '2f4c6a01-5431-46cb-9ada-a81a2dc151c1';
const second = '2f4c6a02-5431-46cb-9ada-a81a2dc151c1';
const roster = [{ child_id: first, name: '가상하린' }, { child_id: second, name: '가상지우' }];
const token = (id: string) => `⟦C:${id}⟧`;
const PARAGRAPH = '두 손으로 공을 굴려 보는 시기임. 이에 교사는 말랑한 공을 마련함. 그러자 공을 굴려 핀을 쓰러뜨림. '
  + '이러한 모습을 바탕으로 거리를 늘려 보도록 지원할 계획임.';

function entry(change: Partial<AreaJournalEntry> = {}): AreaJournalEntry {
  return {
    entry_id: 'E1', child_id: first, area: '신체운동·건강', observed_date: '2026-12-04', memo: '볼링 놀이',
    content: PARAGRAPH, age_months: 26, version: 1, created_at: '', updated_at: '', ...change,
  };
}

// --- 분기 ----------------------------------------------------------------------------------------------------------
test('quarters follow the calendar and move one quarter at a time across years', () => {
  assert.deepEqual(quarterRange('2026-12-05'), { from: '2026-10-01', to: '2026-12-31' });
  assert.deepEqual(quarterRange('2026-02-15'), { from: '2026-01-01', to: '2026-03-31' });
  assert.deepEqual(quarterRange('2028-01-01'), { from: '2028-01-01', to: '2028-03-31' });
  assert.deepEqual(shiftQuarter('2026-10-01', 1), { from: '2027-01-01', to: '2027-03-31' });
  assert.deepEqual(shiftQuarter('2026-01-01', -1), { from: '2025-10-01', to: '2025-12-31' });
  assert.deepEqual(shiftQuarter('2026-11-17', -1), { from: '2026-07-01', to: '2026-09-30' }); // 바꾼 기간에서도 분기로 돌아간다
});

test('a calendar quarter is named, an edited period shows its dates', () => {
  assert.equal(quarterLabel({ from: '2026-10-01', to: '2026-12-31' }), '2026년 4분기 (10~12월)');
  assert.equal(quarterLabel({ from: '2026-04-01', to: '2026-06-30' }), '2026년 2분기 (4~6월)');
  assert.equal(quarterLabel({ from: '2026-10-05', to: '2026-12-31' }), '2026-10-05 ~ 2026-12-31');
});

test('the observation date starts at today, clamped into the period being viewed', () => {
  const quarter = { from: '2026-10-01', to: '2026-12-31' };
  assert.equal(defaultObservedDate('2026-12-05', quarter), '2026-12-05');
  assert.equal(defaultObservedDate('2027-01-10', quarter), '2026-12-31');
  assert.equal(defaultObservedDate('2026-09-01', quarter), '2026-10-01');
});

// --- 한 단락 ---------------------------------------------------------------------------------------------------------
test('an entry is one paragraph, saved only when it is written, and an edit sends only what changed', () => {
  assert.deepEqual(emptyForm('의사소통', '2026-12-04'), { area: '의사소통', observed_date: '2026-12-04', memo: '', content: '' });
  assert.deepEqual(formOf(entry()), { area: '신체운동·건강', observed_date: '2026-12-04', memo: '볼링 놀이', content: PARAGRAPH });
  assert.equal(hasContent(emptyForm('의사소통', '2026-12-04')), false);
  assert.equal(hasContent({ content: '  \n ' }), false);
  assert.equal(hasContent(formOf(entry())), true);
  assert.equal(AREA_JOURNAL_FLOW, '관찰한 행동 → 교사의 지원 → 평가 → 추후 계획');
  const saved = entry();
  const changed = PARAGRAPH.replace('거리를 늘려', '공의 크기를 바꾸어');
  const form = { ...formOf(saved), content: changed, memo: '볼링 놀이, 좋아함' };
  assert.deepEqual(changedFields(saved, form), { memo: '볼링 놀이, 좋아함', content: changed });
  assert.equal(isDirty(formOf(saved), formOf(saved)), false);
  assert.equal(isDirty(formOf(saved), form), true);
});

test('an area opens its latest entry of the period, and the class progress counts filled areas', () => {
  const child: AreaJournalChild = {
    child_id: first, name: '가상하린', age_months: 26, filled_areas: ['신체운동·건강'], notice_count: 3,
    entries: [entry({ entry_id: 'old', observed_date: '2026-10-02' }), entry({ entry_id: 'new', observed_date: '2026-11-20' })],
  };
  assert.equal(latestEntry(child, '신체운동·건강')?.entry_id, 'new');
  assert.equal(latestEntry(child, '자연탐구'), null);
  const empty: AreaJournalChild = { ...child, child_id: second, filled_areas: [], entries: [] };
  assert.equal(progressText([child, empty], 5), '1/10칸 채움');
  assert.equal(ageLabel(26), '26개월');
  assert.equal(ageLabel(null), '개월 수 없음');
  assert.match(ageHint(null), /설정에서 아이 개월 수를 넣으면/);
});

// --- API(가명 처리) --------------------------------------------------------------------------------------------------
test('area journal text is sent with name tokens and comes back with names restored', async context => {
  const sent: Array<{ url: string; method: string; body: string }> = [];
  context.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    sent.push({ url, method: String(options.method ?? 'GET'), body: String(options.body ?? '') });
    if (url.endsWith('/text-privacy')) return Response.json({ supported: true });
    if (url.includes('/draft')) return Response.json({ job_id: 'J1', status: 'completed', error_code: null,
      result: { content: token(first) + '이 공을 굴림.', age_months: 26 } });
    return Response.json(entry({ content: token(first) + '이 공을 굴림.' }));
  });
  const api = createV2Api('https://patpat.example', 'fake', undefined, async () => roster);
  const job = await api.draftAreaJournal(first, { area: '사회관계', observed_date: '2026-12-04', memo: '가상하린이 가상지우와 공놀이' });
  assert.match(sent[1].url, new RegExp(first + '/area-journals/draft\\?protect_text=true$'));
  assert.deepEqual(JSON.parse(sent[1].body), {
    area: '사회관계', observed_date: '2026-12-04', memo: `${token(first)}이 ${token(second)}와 공놀이`,
  });
  assert.equal(job.result?.content, '가상하린이 공을 굴림.');

  const created = await api.createAreaJournal(first, { ...formOf(entry()), content: '가상하린이 공을 굴림.' });
  assert.match(sent[2].url, new RegExp(first + '/area-journals$'));
  assert.equal(JSON.parse(sent[2].body).content, token(first) + '이 공을 굴림.');
  assert.equal(created.content, '가상하린이 공을 굴림.');

  await api.saveAreaJournal(entry({ version: 3 }), { content: '가상하린과 거리를 늘려 볼 계획임.' });
  assert.equal(sent[3].method, 'PATCH');
  assert.match(sent[3].url, /\/area-journals\/E1$/);
  assert.deepEqual(JSON.parse(sent[3].body), { content: token(first) + '과 거리를 늘려 볼 계획임.', expected_version: 3 });
  for (const request of sent) assert.doesNotMatch(request.body, /가상하린|가상지우/);
});

test('the overview, text and delete calls use the period and the entry id', async context => {
  const urls: string[] = [];
  context.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    urls.push(String(options.method ?? 'GET') + ' ' + url);
    if (url.endsWith('/export?from=2026-10-01&to=2026-12-31')) return new Response('이름: 가상하린\n');
    if (String(options.method) === 'DELETE') return new Response(null, { status: 204 });
    return Response.json({ date_from: '2026-10-01', date_to: '2026-12-31', areas: [], children: [] });
  });
  const api = createV2Api('https://patpat.example', 'fake');
  const quarter = { from: '2026-10-01', to: '2026-12-31' };
  assert.equal((await api.areaJournals(quarter)).date_from, '2026-10-01');
  assert.equal(await api.areaJournalText(first, quarter), '이름: 가상하린\n');
  await api.deleteAreaJournal('E1');
  assert.deepEqual(urls, [
    'GET https://patpat.example/api/v2/area-journals?from=2026-10-01&to=2026-12-31',
    `GET https://patpat.example/api/v2/children/${first}/area-journals/export?from=2026-10-01&to=2026-12-31`,
    'DELETE https://patpat.example/api/v2/area-journals/E1',
  ]);
});


// --- 알림장에서 골라 쓰기(2026-12-07 사용자 요청) -----------------------------------------------------------------------
// 영역·관찰일·메모를 고르지 않고 '관찰일지 작성하기' 한 번으로 확정한 알림장에서 AI가 골라 쓴다. 쓴 영역은 막히고, 영역을 누르면 좁힌다.
function childOf(change: Partial<AreaJournalChild> = {}): AreaJournalChild {
  return { child_id: first, name: '가상하린', age_months: 26, filled_areas: [], entries: [], notice_count: 4, ...change };
}

test('written areas are shut and the rest are what is left to write, in the order of the five areas', () => {
  const child = childOf({ filled_areas: ['사회관계', '의사소통'] });
  assert.deepEqual(remainingAreas(child, OBSERVATION_AREAS), ['신체운동·건강', '예술경험', '자연탐구']);
  assert.deepEqual(remainingAreas(childOf(), OBSERVATION_AREAS), [...OBSERVATION_AREAS]);
  assert.deepEqual(remainingAreas(childOf({ filled_areas: [...OBSERVATION_AREAS] }), OBSERVATION_AREAS), []);
  assert.equal(firstEmptyArea(child, OBSERVATION_AREAS), '신체운동·건강');
  assert.equal(firstEmptyArea(childOf({ filled_areas: [...OBSERVATION_AREAS] }), OBSERVATION_AREAS), '신체운동·건강');
});

test('written entries are listed by area, then by date, with a short one-line preview', () => {
  const child = childOf({ entries: [
    entry({ entry_id: 'c', area: '예술경험', observed_date: '2026-10-05' }),
    entry({ entry_id: 'b', area: '신체운동·건강', observed_date: '2026-11-20' }),
    entry({ entry_id: 'a', area: '신체운동·건강', observed_date: '2026-10-02' }),
  ] });
  assert.deepEqual(writtenEntries(child, OBSERVATION_AREAS).map(item => item.entry_id), ['a', 'b', 'c']);
  assert.equal(shortDate('2026-11-04'), '11/04');
  assert.equal(shortDate('11월 4일'), '11월 4일');
  assert.equal(snippet('  두 손으로\n공을   굴려 보는 시기임.  '), '두 손으로 공을 굴려 보는 시기임.');
  assert.equal(snippet('가'.repeat(80)), '가'.repeat(56) + '…');
  assert.equal(snippet('가'.repeat(56)), '가'.repeat(56));
});

test('the write button explains itself when it cannot work, and says how the pick is made when it can', () => {
  const all = [...OBSERVATION_AREAS];
  assert.equal(autoBlockedReason(childOf(), all), null);
  assert.equal(autoBlockedReason(childOf(), []), '5영역을 모두 채웠어요.');
  assert.match(autoBlockedReason(childOf({ notice_count: 0 }), all) ?? '', /확정한 알림장이 없어요.*수동으로 작성/);
  assert.equal(autoBlockedReason(childOf({ notice_count: 0 }), []), '5영역을 모두 채웠어요.');
  // 영역을 누르지 않으면 AI가 알아서 고르므로 카드마다 안내를 되풀이하지 않고, 누른 영역만 알려 준다(조사가 필요 없는 '영역을'로 쓴다)
  assert.equal(autoHint(null), null);
  for (const area of OBSERVATION_AREAS) assert.equal(autoHint(area), `'${area}' 영역을 채울 내용을 골라 써요. 다시 누르면 선택이 풀려요.`);
});

test('an auto draft becomes a savable entry with the notice date and the evidence, and a half-empty result is refused', () => {
  const draft = autoDraftOf({ area: '예술경험', observed_date: '2026-11-04', memo: '노란 나뭇잎을 붙였어요.', content: PARAGRAPH,
    age_months: 25, source_notice_id: 'N1' });
  assert.deepEqual(draft, {
    form: { area: '예술경험', observed_date: '2026-11-04', memo: '노란 나뭇잎을 붙였어요.', content: PARAGRAPH },
    sourceNoticeId: 'N1', ageMonths: 25,
  });
  assert.deepEqual(autoDraftOf({ area: '예술경험', observed_date: '2026-11-04', content: PARAGRAPH })?.form.memo, '');
  assert.equal(autoDraftOf({ area: '예술경험', observed_date: '2026-11-04', content: '  ' }), null);
  assert.equal(autoDraftOf({ observed_date: '2026-11-04', content: PARAGRAPH }), null);
  assert.equal(autoDraftOf({ area: '예술경험', content: PARAGRAPH }), null);
  assert.equal(autoDraftOf(null), null);
});

test('the auto draft call sends only the period and the narrowing area, and the names come back restored', async context => {
  const sent: Array<{ url: string; method: string; body: string }> = [];
  context.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    sent.push({ url, method: String(options.method ?? 'GET'), body: String(options.body ?? '') });
    if (url.endsWith('/text-privacy')) return Response.json({ supported: true });
    return Response.json({ job_id: 'J2', status: 'completed', error_code: null, result: {
      area: '의사소통', observed_date: '2026-11-04', memo: token(first) + '이 "삽 줘"라고 말했어요.', content: token(first) + '이 말함.',
      age_months: 25, source_notice_id: 'N2' } });
  });
  const api = createV2Api('https://patpat.example', 'fake', undefined, async () => roster);
  const quarter = { from: '2026-10-01', to: '2026-12-31' };
  const job = await api.autoDraftAreaJournal(first, { range: quarter, area: '의사소통', excludeNoticeIds: ['N1'] });
  const call = sent.find(item => item.url.includes('/auto-draft'));
  assert.ok(call);
  assert.equal(call.method, 'POST');
  assert.match(call.url, new RegExp(first + '/area-journals/auto-draft\\?protect_text=true$'));
  assert.deepEqual(JSON.parse(call.body), {
    date_from: '2026-10-01', date_to: '2026-12-31', area: '의사소통', exclude_notice_ids: ['N1'],
  });
  assert.equal(job.result?.memo, '가상하린이 "삽 줘"라고 말했어요.');
  assert.equal(job.result?.content, '가상하린이 말함.');

  sent.length = 0;
  await api.autoDraftAreaJournal(second, { range: quarter });
  assert.deepEqual(JSON.parse(sent.find(item => item.url.includes('/auto-draft'))!.body), {
    date_from: '2026-10-01', date_to: '2026-12-31', exclude_notice_ids: [],
  });

  // 2026-12-08: '그래도 채워 쓰기'만 force를 보낸다
  sent.length = 0;
  await api.autoDraftAreaJournal(second, { range: quarter, area: '의사소통', force: true });
  assert.deepEqual(JSON.parse(sent.find(item => item.url.includes('/auto-draft'))!.body), {
    date_from: '2026-10-01', date_to: '2026-12-31', area: '의사소통', exclude_notice_ids: [], force: true,
  });
});

// 2026-12-08 사용자 요청: 알림장에 그 영역으로 쓸 내용이 없으면 억지로 쓰지 않고 알려 준다.
test('a nothing-fits result is told apart from a draft and names the areas it could not fill', () => {
  assert.deepEqual(noFitAreas({ fits: false, areas: ['의사소통'] }), ['의사소통']);
  assert.equal(autoDraftOf({ fits: false, areas: ['의사소통'] }), null);
  assert.equal(noFitAreas({ area: '의사소통', observed_date: '2026-11-04', content: PARAGRAPH }), null);
  assert.equal(noFitAreas(null), null);
  assert.equal(noFitMessage(['의사소통']), "이 기간 알림장에는 '의사소통' 영역으로 쓸 내용이 없어요.");
  assert.equal(noFitMessage(['의사소통', '자연탐구']), '이 기간 알림장에는 남은 영역(의사소통, 자연탐구)으로 쓸 내용이 없어요.');
});
