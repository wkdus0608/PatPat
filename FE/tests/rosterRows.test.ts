import assert from 'node:assert/strict';
import test from 'node:test';
import { emptyRow, parseMonths, pastedRows, rosterProblem, splitNameAndMonths } from '../src/auth/rosterRows';

// --- 첫 설정: 아이 이름과 개월 수만 받는다(2026-12-04 멘토 피드백) -----------------------------------------------
test('a line splits into the name and the months after it', () => {
  assert.deepEqual(splitNameAndMonths('하준 26'), { name: '하준', months: '26' });
  assert.deepEqual(splitNameAndMonths(' 김서아 30개월 '), { name: '김서아', months: '30' });
  assert.deepEqual(splitNameAndMonths('도윤,18'), { name: '도윤', months: '18' });
  assert.deepEqual(splitNameAndMonths('하늘'), { name: '하늘', months: '' });
});

test('a pasted list becomes one row per line, a single line is not a paste', () => {
  assert.equal(pastedRows('하준'), null);
  assert.deepEqual(pastedRows('하준 26\n서아 30\n\n도윤'), [
    { name: '하준', months: '26' }, { name: '서아', months: '30' }, { name: '도윤', months: '' },
  ]);
});

test('months are optional but must be a number from 0 to 120', () => {
  assert.equal(parseMonths(''), null);
  assert.equal(parseMonths('26'), 26);
  assert.equal(parseMonths('26개월'), 26);
  assert.equal(parseMonths('두 살'), undefined);
  assert.equal(parseMonths('130'), undefined);
});

test('the roster needs one child, readable months and no repeated new name', () => {
  const row = (name: string, months = '') => ({ ...emptyRow(), name, months });
  assert.equal(rosterProblem([row(''), row('')]), '아이를 한 명 이상 적어 주세요.');
  assert.match(rosterProblem([row('하준', '두 살')]) ?? '', /하준의 개월 수/);
  assert.match(rosterProblem([row('하준'), row('하준')]) ?? '', /같은 이름\(하준\)/);
  assert.equal(rosterProblem([row('하준', '26'), row('서아'), row('')]), null);
});
