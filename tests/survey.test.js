'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const noPython = spawnSync('python3', ['--version']).status !== 0;
// '결론' 이 있으면 AI 로 보는 가짜 모델
const MODEL = { threshold: 0.5, preprocess: { ending_regex: '(?!)', ending_token: '', lowercase: true }, ngram_range: [2, 2],
  vocab: { 결론: 0 }, idf: [1], coef: [10], intercept: -5 };
const HEAD = ['타임스탬프', '이메일 주소', 'AI 없이 직접 쓴 LinkedIn 글', 'AI 없이 직접 쓴 LinkedIn 글 2 (선택)', '그 글을 쓴 시기',
  '같은 주제로 ChatGPT나 Gemini에 시켜서 나온 글', '사용한 AI와 입력한 프롬프트', '제출한 글을 AI 모델의 시험에 쓰는 데 동의합니다'];
const post = (s) => `${s} 배포를 하다가 설정 파일을 잘못 건드려서 한참 헤맸다.\n`.repeat(6);

function run(rows, { head = HEAD, args = [], bom = '\uFEFF' } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'aipd-survey-'));
  const at = (f) => path.join(dir, f);
  const cell = (c) => `"${c.replace(/"/g, '""')}"`;
  fs.writeFileSync(at('a.csv'), bom + [head, ...rows].map((r) => r.map(cell).join(',')).join('\r\n'));
  fs.writeFileSync(at('m.json'), JSON.stringify(MODEL));
  const r = spawnSync('python3', [path.join(ROOT, 'scripts/check_survey.py'), at('a.csv'), '--model', at('m.json'), '--out', at('o.jsonl'), ...args],
    { encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
  const saved = fs.existsSync(at('o.jsonl')) ? fs.readFileSync(at('o.jsonl'), 'utf8') : '';
  fs.rmSync(dir, { recursive: true });
  return { ...r, saved, rows: saved.split('\n').filter(Boolean).map(JSON.parse) };
}

const ROWS = [
  ['1', 'kim@example.com', post('첫째'), post('결론'), '2022년 11월 이전', post('결론 하나'), 'ChatGPT, "회고 써줘"', '동의합니다'],
  ['2', 'lee@example.com', post('둘째 010-1234-5678 me@example.com https://a.kr/x'), '', '2022년 11월 이후', post('셋째'), '제미나이', '동의합니다'],
  ['3', '', post('넷째'), '', '', '', '', '동의하지 않습니다'],
  ['4', '', post('첫째'), '짧은 글', '', 'We finished the migration last week and it looks normal. '.repeat(5), '', '동의합니다'],
];

test('설문 측정', { skip: noPython && 'python3 가 없음' }, async (t) => {
  const r = run(ROWS);
  assert.equal(r.status, 0, r.stderr);
  await t.test('오탐률과 탐지율을 나눠서 계산', () => {
    assert.match(r.stdout, /오탐률[^\n]*\n {2}전체: 33\.3% \(3개 중 1개/);
    assert.match(r.stdout, /탐지율[^\n]*\n {2}전체: 50\.0% \(2개 중 1개/);
    assert.match(r.stdout, /ChatGPT: 100\.0%/);
    assert.match(r.stdout, /Gemini: 0\.0%/);
  });
  await t.test('짧은 글·다른 언어·미동의·중복은 빼고 센다', () => assert.match(r.stdout, /너무 짧음 1 · 한국어 아님 1 · 동의 안 함 1 · 중복 1/));
  await t.test('글이 적으면 통과라고 하지 않음', () => assert.equal((r.stdout.match(/아직 모름/g) || []).length, 2));
  await t.test('개인정보와 미동의 글은 저장하지 않음', () => {
    assert.doesNotMatch(r.saved + r.stdout, /example\.com|1234-5678|a\.kr/);
    assert.ok(!r.rows.some((x) => x.text.startsWith('넷째')));
    assert.ok(r.rows.some((x) => x.text.includes('[전화번호] [이메일] [링크]')));
  });
  await t.test('동의 열이 없으면 멈춤', () => {
    const cut = (x) => x.slice(0, -1);
    assert.notEqual(run(ROWS.map(cut), { head: cut(HEAD) }).status, 0);
    assert.equal(run(ROWS.map(cut), { head: cut(HEAD), args: ['--no-consent-column'] }).status, 0);
  });
});
