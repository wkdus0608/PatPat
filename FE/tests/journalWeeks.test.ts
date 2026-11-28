import assert from 'node:assert/strict';
import test from 'node:test';
import { groupWeeks, togglePick, weekLabel, weekStart } from '../src/writing/journalWeeks';

test('a week starts on Monday, as the server counts it', () => {
  assert.equal(weekStart('2026-11-09'), '2026-11-09');
  assert.equal(weekStart('2026-11-15'), '2026-11-09');
  assert.equal(weekStart('2026-11-16'), '2026-11-16');
  assert.equal(weekStart('2027-01-01'), '2026-12-28');
  assert.equal(weekLabel('2026-11-09'), '11월 9일 주');
});

test('dates are grouped by week in order', () => {
  assert.deepEqual(groupWeeks(['2026-11-16', '2026-11-10', '2026-11-09', '2026-11-10']), [
    ['2026-11-09', ['2026-11-09', '2026-11-10']],
    ['2026-11-16', ['2026-11-16']],
  ]);
});

test('a week keeps one or two records', () => {
  assert.deepEqual(togglePick(['2026-11-10'], '2026-11-09', true), { dates: ['2026-11-09', '2026-11-10'] });
  assert.ok('error' in togglePick(['2026-11-09', '2026-11-10'], '2026-11-11', true));
  assert.deepEqual(togglePick(['2026-11-09', '2026-11-10'], '2026-11-09', false), { dates: ['2026-11-10'] });
  assert.ok('error' in togglePick(['2026-11-10'], '2026-11-10', false));
});
