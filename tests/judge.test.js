'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { judge } = require('../src/judge.js');

const KO = '오늘은 배포를 하다가 설정 파일을 잘못 건드려서 한참 헤맸다. '.repeat(6);
const EN = 'We finished the migration last week and the dashboards look normal. '.repeat(4);
const fake = (s) => ({ score: () => s });

test('한국어는 모델 점수와 기준점으로 정한다', () => {
  assert.equal(judge(KO, fake(0.6), 0.6).label, 'ai');
  assert.equal(judge(KO, fake(0.59), 0.6).label, 'none');
  assert.equal(judge(KO, fake(0.6), 0.6).engine, 'model');
});

test('영어 글과 모델이 없는 경우는 규칙으로 정한다', () => {
  assert.deepEqual([judge(EN, fake(1)).label, judge(EN, fake(1)).engine], ['none', 'rules']);
  assert.equal(judge(KO, null).engine, 'rules');
  assert.equal(judge("I'm thrilled to announce my new role. Here's the thing. The result? A game-changer. ".repeat(2) + 'What do you think?', null).label, 'ai');
});

test('모델이 배우지 않은 짧은 한국어 글은 판단하지 않는다', () => {
  assert.equal(judge(KO.slice(0, 120), fake(1)).label, 'short');
});

test('의심한 글에서 점수를 올린 문장을 보여준다', () => {
  const { create } = require('../src/model.js');
  const m = create({ preprocess: { ending_regex: '(?!)', ending_token: '', lowercase: true, strip_regex: '(?<!\\S)#\\S+' }, ngram_range: [1, 3],
    vocab: { 결론: 0, 배포: 1, 헤: 2 }, idf: [1.5, 1.2, 1.1], coef: [9, -1, -0.5], intercept: -2 });
  const text = `${KO}\n이번 결론은 꽤 분명합니다! #결론 ${KO}`;
  const sum = m.explain(text).reduce((a, s) => a + s.value, -2);
  assert.ok(Math.abs(1 / (1 + Math.exp(-sum)) - m.score(text)) < 1e-12);
  const r = judge(text, m, 0);
  assert.deepEqual(r.sentences, ['이번 결론은 꽤 분명합니다!']);
  assert.deepEqual(judge(text, m, 1.1).sentences, []);
});

test('긴 글은 700자 구간마다 점수를 내고 중간값을 쓴다', () => {
  const { windows, windowScore } = require('../src/judge.js');
  const long = '첫 문단은 사람이 쓴 것 같은 문장이다. '.repeat(40) + '마지막 문단은 아주 짧다.';
  const parts = windows(long);
  assert.ok(parts.length >= 2);
  parts.forEach((p) => assert.ok(Array.from(p).length <= 700));
  assert.ok(parts.every((p) => /[.다]$/.test(p)), '문장 끝에서 자른다');
  // 짧은 글은 구간이 하나라 점수가 통째로 낸 것과 같다
  assert.deepEqual(windows(KO), [KO]);
  // 세 구간 점수 0.9, 0.1, 0.2 → 중간값 0.2
  const scores = [0.9, 0.1, 0.2];
  let i = 0;
  const m = { score: () => scores[i++] };
  const three = '가나다라마바사아자차 문장이다. '.repeat(120);
  assert.equal(windows(three).length, 3);
  assert.equal(windowScore(m, three), 0.2);
});

test('이모지가 있어도 700글자(코드 포인트) 기준으로 자른다', () => {
  const { windows } = require('../src/judge.js');
  const text = '🚀 배포를 마쳤다. '.repeat(100);
  windows(text).forEach((p) => assert.ok(Array.from(p).length <= 700));
});
