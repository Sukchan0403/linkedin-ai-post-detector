'use strict';
/*
 * src/content.js 를 실제 크롬(헤드리스)에서 돌려 보는 테스트. 크롬이 없으면 건너뛴다.
 * LinkedIn 대신 비슷한 구조의 로컬 페이지를 쓴다. 실제 LinkedIn 화면을 검증하지는 않는다.
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const CHROME = [process.env.CHROME_PATH, '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium'].find((p) => p && fs.existsSync(p));

const HUMAN = '오늘 해커톤 끝남 ㅋㅋ 밤새서 만든 거 결국 데모 직전에 서버 터져서 로컬로 시연함;; 그래도 심사위원분이 아이디어 좋다고 해주셔서 다행이었음. 팀원들 진짜 고생 많았고 다음엔 배포부터 미리 해두기로 함 ㅠㅠ 사진은 새벽 네 시의 우리 모습인데 다들 눈이 반쯤 감겨 있음. 집 가서 열두 시간 잤다';
const AI = '결론부터 말하면, 실패는 끝이 아니라 시작입니다.\n\n✅ 작은 성공을 쌓는 것\n✅ 끊임없이 도전하는 것\n✅ 피드백을 받는 것\n\n이 경험을 통해 배운 점은 다음과 같습니다.\n\n여러분은 어떻게 생각하시나요? 작은 변화가 모여 큰 차이를 만든다고 믿습니다. 오늘도 한 걸음 나아가시길 바랍니다.';
// '결론' 이 있으면 AI 로 보는 가짜 모델. 진짜 모델 파일은 Git 에 없어서 테스트에 쓰지 않는다
const MODEL = { threshold: 0.5, preprocess: { ending_regex: '(?!)', ending_token: '', lowercase: true }, ngram_range: [2, 2],
  vocab: { 결론: 0 }, idf: [1], coef: [10], intercept: -5 };
const EN = 'We finished the migration last week and the dashboards look normal. '.repeat(4);
const box = (t, tag = 'span') => `<${tag} dir="ltr" style="white-space:pre-wrap">${t}</${tag}>`;

// 글 번호가 없고 클래스명도 알 수 없는 실제 화면과 비슷한 구조
const plain = (n, age, t) => `<div><div><div><a>${n}</a><span>개발자 | 4년차</span><p>${age}</p></div></div><div><div>${box(t, 'p')}</div></div></div>`;

const PAGES = {
  // 알려진 구조: 본문 + 댓글
  '/feed/known': `<main><div data-urn="urn:li:activity:1"><div class="update-components-text">${HUMAN}</div>
    <div class="x1">${box(AI)}</div></div></main>`,
  // 클래스명이 바뀐 구조: 글 2개, 첫 글에 댓글 2개
  '/feed/unknown': `<main componentkey="feed"><div role="listitem" id="p1">${box(HUMAN, 'p')}
    <div role="article">${box(AI)}</div><div>${box(AI)}</div></div><div role="listitem" id="p2">${box(AI, 'p')}</div></main>`,
  // 글마다 감싸는 상자를 구분할 수 없는 구조: 글을 놓치면 안 된다
  '/feed/flat': `<main componentkey="feed"><div>${box(HUMAN, 'p')}</div><div>${box(AI, 'p')}</div></main>`,
  '/in/someone/': `<main><section>${box(HUMAN)}</section></main>`,
  '/in/someone/recent-activity/all/': `<main><section role="listitem"><a href="/feed/update/urn:li:activity:6500000000000000000/">글 보기</a>${box(HUMAN + ' 옛날')}</section></main>`,
  '/feed/short': `<main><div data-urn="urn:li:activity:9"><div class="update-components-text">${AI.slice(0, 100)}</div></div></main>`,
  '/feed/english': `<main><div data-urn="urn:li:activity:8"><div class="update-components-text">${EN}</div></div></main>`,
  '/feed/nomodel': `<main><div data-urn="urn:li:activity:7"><div class="update-components-text">${HUMAN}</div></div></main>`,
  '/in/plain/recent-activity/all/': `<main componentkey="x"><div>${plain('가', '4년 • 수정됨 •', HUMAN + ' 하나')}${plain('나', '2개월 •', HUMAN + ' 둘')}${plain('다', '', HUMAN + ' 셋')}</div></main>`,
  '/feed/more': `<main><div componentkey="m">${plain('라', '5년 •', HUMAN + ' 넷 …더보기')}</div></main>`,
  '/feed/recycle': `<main><div data-urn="urn:li:activity:1"><div class="update-components-text" style="white-space:pre-wrap">${HUMAN}</div></div></main>`,
  '/feed/tabA': `<main><div data-urn="urn:li:activity:A"><div class="update-components-text">${HUMAN}</div></div></main>`,
  '/feed/tabB': `<main><div data-urn="urn:li:activity:B"><div class="update-components-text">${HUMAN}</div></div></main>`,
};

// 저장소는 탭(iframe)들이 함께 쓰고, 실제처럼 비동기로 응답한다
const STUB = `
  const top_ = window.parent, copy = (v) => JSON.parse(JSON.stringify(v)), wait = () => new Promise((r) => setTimeout(r, 60));
  window.chrome = { runtime: { onMessage: { addListener() {} },
    async sendMessage() { await wait(); if (location.pathname === '/feed/nomodel') throw new Error('no model'); return ${JSON.stringify(MODEL)}; } }, storage: { onChanged: { addListener() {} }, local: {
    async get(k) { await wait(); const s = top_.store; return copy(typeof k === 'string' ? (k in s ? { [k]: s[k] } : {}) : { ...k, ...s }); },
    async set(v) { await wait(); Object.assign(top_.store, copy(v)); } } } };`;

const RUNNER = `
  window.store = {};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const open_ = (p) => new Promise((r) => { const f = document.createElement('iframe'); f.width = 600; f.height = 400;
    f.onload = () => r(f.contentDocument); f.src = p; document.body.append(f); });
  const badges = (d) => [...d.querySelectorAll('.aipd')].map((b) => ({ label: b.className.replace(/.*aipd--/, ''),
    text: b.textContent, before: b.nextElementSibling.textContent.slice(0, 8), post: (b.closest('[id]') || {}).id }));
  (async () => {
    const out = {}, docs = {};
    await Promise.all(${JSON.stringify(Object.keys(PAGES))}.map(async (p) => { docs[p] = await open_(p); }));
    await sleep(700);
    for (const p in docs) out[p] = badges(docs[p]);
    const t = docs['/feed/recycle'].querySelector('.update-components-text');
    const next = ${JSON.stringify(AI)};
    t.textContent = next.padEnd(${HUMAN.length} + 5, ' .').slice(0, Math.max(next.length, ${HUMAN.length} + 5));
    t.closest('[data-urn]').setAttribute('data-urn', 'urn:li:activity:2');
    out.lengthGap = Math.abs(t.innerText.length - ${HUMAN.length});
    const more = docs['/feed/more'].querySelector('p[dir]');
    more.textContent = more.textContent.replace('…더보기', '그리고 뒤에 이어지는 이야기가 더 있음');
    await sleep(900);
    out.recycled = badges(docs['/feed/recycle']);
    docs['/feed/tabA'].querySelector('.aipd__fb-btn').click();
    docs['/feed/tabB'].querySelector('.aipd__fb-btn').click();
    await sleep(2200);
    out.ids = Object.keys(store.results || {}); out.years = Object.values(store.results || {}).map((x) => x.postedAt && Math.floor((Date.now() - x.postedAt) / 31557600000));
    out.dates = Object.values(store.results || {}).map((x) => x.postedAt).filter(Boolean); out.feedback = (store.feedback || []).map((f) => f.id);
    await fetch('/done', { method: 'POST', body: JSON.stringify(out) });
  })().catch((e) => fetch('/done', { method: 'POST', body: JSON.stringify({ error: String(e.stack) }) }));`;

async function run() {
  let done;
  const result = new Promise((r) => { done = r; });
  const html = (b) => `<!DOCTYPE html><meta charset="utf-8"><body>${b}`;
  const server = http.createServer((req, res) => {
    if (req.url === '/done') {
      let b = '';
      req.on('data', (c) => { b += c; }).on('end', () => { res.end(); done(JSON.parse(b)); });
      return;
    }
    const js = req.url.match(/^\/src\/(detector|model|judge|postdate|content)\.js$/);
    if (js) {
      const file = js[1] === 'content' && process.env.CONTENT_JS ? process.env.CONTENT_JS : path.join(ROOT, 'src', `${js[1]}.js`);
      res.setHeader('content-type', 'text/javascript; charset=utf-8');
      return void res.end(fs.readFileSync(file));
    }
    res.setHeader('content-type', 'text/html; charset=utf-8');
    if (req.url === '/') return void res.end(html(`<script>${RUNNER}</script>`));
    if (PAGES[req.url]) return void res.end(html(`${PAGES[req.url]}<script>${STUB}</script><script src="/src/detector.js"></script><script src="/src/model.js"></script><script src="/src/judge.js"></script><script src="/src/postdate.js"></script><script src="/src/content.js"></script>`));
    res.statusCode = 404;
    res.end();
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'aipd-test-'));
  const chrome = spawn(CHROME, ['--headless=new', '--disable-gpu', '--no-first-run', `--user-data-dir=${profile}`,
    `http://127.0.0.1:${server.address().port}/`], { stdio: 'ignore' });
  const closed = new Promise((r) => chrome.on('exit', r));
  let timer;
  try {
    return await Promise.race([result, new Promise((_, no) => { timer = setTimeout(() => no(new Error('크롬 응답 없음')), 30000); })]);
  } finally {
    clearTimeout(timer);
    chrome.kill();
    await closed;
    server.closeAllConnections();
    server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}

test('content.js (크롬)', { skip: !CHROME && '크롬이 없음' }, async (t) => {
  const r = await run();
  assert.equal(r.error, undefined);
  const where = (p) => r[p].map((b) => b.post);

  await t.test('알려진 구조에서는 본문에만 배지, 댓글에는 없음', () => assert.deepEqual(r['/feed/known'].map((b) => b.label), ['none']));
  await t.test('구조가 바뀌어도 글마다 하나, 댓글에는 없음', () => assert.deepEqual(where('/feed/unknown'), ['p1', 'p2']));
  await t.test('글 상자를 구분할 수 없어도 글을 놓치지 않음', () => assert.equal(r['/feed/flat'].length, 2));
  await t.test('프로필 소개글에는 배지 없음', () => assert.deepEqual(r['/in/someone/'], []));
  await t.test('프로필의 활동 글에는 배지 있음', () => assert.equal(r['/in/someone/recent-activity/all/'].length, 1));
  await t.test('글 안의 링크에서 올린 시각을 저장', () => assert.ok(r.dates.includes(Number(6500000000000000000n >> 22n))));
  await t.test('글 번호가 없으면 화면의 "4년 •"을 읽고, 옆 글의 날짜는 쓰지 않음', () => {
    assert.equal(r.years.filter((y) => y === 4).length, 1);
    assert.equal(r.years.filter((y) => y === 0).length, 1);
  });
  await t.test('더보기를 눌러도 한 번만 셈', () => assert.equal(r.years.filter((y) => y === 5).length, 1));
  await t.test('요소가 다른 글로 재사용되면 길이가 비슷해도 다시 분석', () => {
    assert.ok(r.lengthGap < 20, `길이 차이 ${r.lengthGap}`);
    assert.deepEqual([r['/feed/recycle'][0].label, r.recycled.length, r.recycled[0].label], ['none', 1, 'ai']);
    assert.ok(r.ids.includes('urn:li:activity:2'));
  });
  await t.test('한국어는 모델, 영어와 모델이 없을 때는 규칙으로 판단', () => {
    assert.match(r['/feed/known'][0].text, /학습 모델/);
    assert.match(r['/feed/english'][0].text, /뚜렷한 흔적 없음.*문체 패턴/);
    assert.match(r['/feed/nomodel'][0].text, /뚜렷한 흔적 없음.*문체 패턴/);
    assert.equal(r['/feed/short'][0].label, 'short');
  });
  await t.test('여러 탭이 동시에 저장해도 결과와 피드백이 남음', () => {
    for (const id of ['urn:li:activity:A', 'urn:li:activity:B']) {
      assert.ok(r.ids.includes(id), `결과 ${id}`);
      assert.ok(r.feedback.includes(id), `피드백 ${id}`);
    }
  });
});
