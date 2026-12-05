// 분기 영역 관찰일지(2026-12-04 멘토 피드백, 사용자 결정: 분기는 달력 기준이고 화면에서 바꿀 수 있음). 가상 이름만 쓴다.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createV2Api, type AreaJournalChild, type AreaJournalEntry } from '../src/api/v2';
import {
  ageHint, ageLabel, changedFields, defaultObservedDate, emptyForm, formOf, isDirty, latestEntry, missingParts, progressText,
} from '../src/writing/areaJournal';
import { quarterLabel, quarterRange, shiftQuarter } from '../src/writing/journalRange';

const first = '2f4c6a01-5431-46cb-9ada-a81a2dc151c1';
const second = '2f4c6a02-5431-46cb-9ada-a81a2dc151c1';
const roster = [{ child_id: first, name: '가상하린' }, { child_id: second, name: '가상지우' }];
const token = (id: string) => `⟦C:${id}⟧`;

function entry(change: Partial<AreaJournalEntry> = {}): AreaJournalEntry {
  return {
    entry_id: 'E1', child_id: first, area: '신체운동·건강', observed_date: '2026-12-04', memo: '볼링 놀이',
    development: '두 손으로 공을 굴려 보는 시기임.', support: '말랑한 공을 마련함.', reaction: '공을 굴려 핀을 쓰러뜨림.',
    plan: '거리를 늘려 보도록 지원할 계획임.', age_months: 26, version: 1, created_at: '', updated_at: '', ...change,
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

// --- 네 부분 ---------------------------------------------------------------------------------------------------------
test('an entry is saved only with all four parts, and an edit sends only what changed', () => {
  assert.deepEqual(missingParts(emptyForm('의사소통', '2026-12-04')), ['발달 수준', '교사의 지원', '아이의 반응', '앞으로의 지원']);
  assert.deepEqual(missingParts({ ...formOf(entry()), plan: '  ' }), ['앞으로의 지원']);
  assert.deepEqual(missingParts(formOf(entry())), []);
  const saved = entry();
  const form = { ...formOf(saved), plan: '공의 크기를 바꾸어 보도록 지원할 계획임.', memo: '볼링 놀이, 좋아함' };
  assert.deepEqual(changedFields(saved, form), { memo: '볼링 놀이, 좋아함', plan: '공의 크기를 바꾸어 보도록 지원할 계획임.' });
  assert.equal(isDirty(formOf(saved), formOf(saved)), false);
  assert.equal(isDirty(formOf(saved), form), true);
});

test('an area opens its latest entry of the period, and the class progress counts filled areas', () => {
  const child: AreaJournalChild = {
    child_id: first, name: '가상하린', age_months: 26, filled_areas: ['신체운동·건강'],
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
      result: { development: '', support: '', reaction: token(first) + '이 공을 굴림.', plan: '', age_months: 26 } });
    return Response.json(entry({ reaction: token(first) + '이 공을 굴림.' }));
  });
  const api = createV2Api('https://patpat.example', 'fake', undefined, async () => roster);
  const job = await api.draftAreaJournal(first, { area: '사회관계', observed_date: '2026-12-04', memo: '가상하린이 가상지우와 공놀이' });
  assert.match(sent[1].url, new RegExp(first + '/area-journals/draft\\?protect_text=true$'));
  assert.deepEqual(JSON.parse(sent[1].body), {
    area: '사회관계', observed_date: '2026-12-04', memo: `${token(first)}이 ${token(second)}와 공놀이`,
  });
  assert.equal(job.result?.reaction, '가상하린이 공을 굴림.');

  const created = await api.createAreaJournal(first, { ...formOf(entry()), reaction: '가상하린이 공을 굴림.' });
  assert.match(sent[2].url, new RegExp(first + '/area-journals$'));
  assert.equal(JSON.parse(sent[2].body).reaction, token(first) + '이 공을 굴림.');
  assert.equal(created.reaction, '가상하린이 공을 굴림.');

  await api.saveAreaJournal(entry({ version: 3 }), { plan: '가상하린과 거리를 늘려 볼 계획임.' });
  assert.equal(sent[3].method, 'PATCH');
  assert.match(sent[3].url, /\/area-journals\/E1$/);
  assert.deepEqual(JSON.parse(sent[3].body), { plan: token(first) + '과 거리를 늘려 볼 계획임.', expected_version: 3 });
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
