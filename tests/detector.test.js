const test = require('node:test');
const assert = require('node:assert/strict');
const { analyze } = require('../src/detector.js');

const AI_EN = `I'm thrilled to announce that I've joined Acme as a Senior Product Manager! 🚀

But here's the thing — this journey wasn't easy.

The result? A complete shift in how I think about leadership.

Here's what I learned along the way:

✅ Growth happens outside your comfort zone
✅ Mentorship is a game-changer
✅ Consistency beats intensity

It's not about the title. It's about the impact you create.

Success isn't just about hard work — it's about resilience, curiosity, and community.

What do you think? Agree?

#Leadership #Growth #CareerJourney #Mindset`;

const HUMAN_EN = `ok so i finally shipped the thing lol. took way longer than i thought because the auth flow kept breaking on safari and i had no idea why for like 3 days. turns out it was a cookie SameSite issue, which, sure, classic. anyway it's live now, link in comments if you wanna break it. huge thanks to Min for debugging with me at 2am!!`;

const AI_KO = `결론부터 말하면, 실패는 끝이 아니라 시작입니다.

지난 1년간 저는 세 번의 프로젝트에서 실패했습니다.

결과는? 그 어느 때보다 성장한 제가 있었습니다.

이 경험을 통해 배운 점은 다음과 같습니다.

✅ 작은 성공을 꾸준히 쌓는 것
✅ 피드백을 두려워하지 않는 것
✅ 끊임없이 도전하는 것

성장은 단순히 결과가 아니라 과정입니다.

여러분은 어떻게 생각하시나요?

#성장 #커리어 #회고`;

const HUMAN_KO = `오늘 해커톤 끝남 ㅋㅋ 밤새서 만든 거 결국 데모 직전에 서버 터져서 로컬로 시연함;; 그래도 심사위원분이 아이디어 좋다고 해주셔서 다행이었음. 팀원들 진짜 고생 많았고 다음엔 배포부터 미리 해두기로 함 ㅠㅠ 사진은 새벽 4시의 우리 모습`;

// 반말로 다시 쓴 뉴스 요약형 글 (실제 피드에서 놓쳤던 유형)
const NEWS_DIGEST_KO = `'100일의 거짓말'이 끝났는데도 박진영이 12월 배우 브랜드평판 1위를 찍었어. 한국기업평판연구소가 11월 22일부터 12월 22일까지 배우 100명의 빅데이터 1억2810만여 개를 분석한 결과야. 박진영의 지수는 726만3847, 2위 김유정은 614만9439로 같은 작품 두 주연 사이에 110만 넘는 차이가 났어. 연구소는 종영 이후 예능과 광고에서 활약한 점을 배경으로 꼽았고, 네 가지 세부 지수가 모두 160만을 넘었대. 3위는 전도연, 4·5위는 신민아와 김혜윤이었고. 다만 민간 연구소의 온라인 데이터 지수라 인기나 연기력을 그대로 잰 숫자는 아니래. 그럼 이 기세가 1월 순위까지 이어질까? 👀

원문 링크는 첫 댓글에 남겨둘게.`;

// 같은 뉴스를 사람이 공유한 글 (오탐 방지용)
const NEWS_SHARE_HUMAN_KO = `오늘 본 기사인데 좀 의외였음. 박진영이 12월 배우 브랜드평판 1위라는데 드라마 끝난 지 꽤 됐는데도 1위인 건 신기하다 ㅋㅋ 예능이랑 광고 효과가 큰 듯. 나는 김유정이 1위일 줄 알았는데 2위였고 3위는 전도연이었음.`;

const NEWS_SHARE_FORMAL_KO = `오늘 발표된 12월 배우 브랜드평판에서 박진영 배우가 1위를 했다고 합니다. 개인적으로 드라마를 재밌게 봐서 반가운 소식이네요. 저는 특히 종영 후 예능에서 보여준 모습이 인상적이었습니다. 2위는 김유정 배우, 3위는 전도연 배우였습니다. 기사 링크는 첫 댓글에 남깁니다.`;

test('반말 뉴스 요약형 AI 글은 사람 문체로 나오지 않는다', () => {
  const r = analyze(NEWS_DIGEST_KO);
  assert.notEqual(r.label, 'human', JSON.stringify(r, null, 2));
  const ids = r.reasons.map((x) => x.id);
  for (const id of ['ko-hedge', 'ko-speculative-ending', 'link-in-comment', 'ko-news-digest']) {
    assert.ok(ids.includes(id), `${id} 규칙이 걸려야 함: ${ids}`);
  }
});

test('사람이 뉴스를 공유한 글은 AI로 찍지 않는다', () => {
  for (const t of [NEWS_SHARE_HUMAN_KO, NEWS_SHARE_FORMAL_KO]) {
    const r = analyze(t);
    assert.notEqual(r.label, 'ai', JSON.stringify(r, null, 2));
  }
});

test('짧은 글은 판정하지 않는다', () => {
  const r = analyze('Great news everyone!');
  assert.equal(r.label, 'short');
  assert.equal(r.score, null);
});

test('전형적인 AI 영어 글은 높은 점수', () => {
  const r = analyze(AI_EN);
  assert.equal(r.label, 'ai', JSON.stringify(r, null, 2));
  assert.ok(r.reasons.length >= 4);
});

test('구어체 영어 글은 사람 쪽', () => {
  const r = analyze(HUMAN_EN);
  assert.equal(r.label, 'human', JSON.stringify(r, null, 2));
});

test('전형적인 AI 한국어 글은 높은 점수', () => {
  const r = analyze(AI_KO);
  assert.equal(r.label, 'ai', JSON.stringify(r, null, 2));
});

test('구어체 한국어 글은 사람 쪽', () => {
  const r = analyze(HUMAN_KO);
  assert.equal(r.label, 'human', JSON.stringify(r, null, 2));
});

test('한국어는 더 짧은 글도 판정한다', () => {
  const ko = '결론부터 말하면, 실패는 끝이 아니라 시작입니다. 결과는? 그 어느 때보다 성장한 제가 있었습니다. 여러분은 어떻게 생각하시나요?';
  assert.ok(ko.length < 120);
  assert.notEqual(analyze(ko).label, 'short');
});

test('LinkedIn "더보기" 꼬리와 hashtag 표기를 정리한다', () => {
  const { normalize } = require('../src/detector.js');
  assert.equal(normalize('hello world …see more'), 'hello world');
  assert.equal(normalize('tags hashtag\n#ai'), 'tags #ai');
});

test('근거는 영향이 큰 순서로 정렬된다', () => {
  const r = analyze(AI_EN);
  for (let i = 1; i < r.reasons.length; i++) {
    assert.ok(Math.abs(r.reasons[i - 1].points) >= Math.abs(r.reasons[i].points));
  }
});

module.exports = { AI_EN, HUMAN_EN, AI_KO, HUMAN_KO };

// ── 목록 서식 오탐 방지 ─────────────────────────────
// 실제 오탐 사례의 구조(긴 한국어 본문 + ▪️ 영어 강연 요약)를 본떠 새로 쓴 글
const KO_TALK_RECAP = `지난주에는 후배들과 오랜만에 저녁 모임을 가졌다. 이번에는 다들 말수가 적었는데 이유는 잘 모르겠다 비가 와서 그런 것 같기도 하고 월요일이라 다들 피곤했던 것 같기도 하다.

주말에는 동네 도서관에서 열린 진로 행사에 발표자로 참석했다. 대략 40명 정도 온 듯 하고 대부분 대학생이었지만 부모님과 같이 온 고등학생도 몇 있었다. 늘 하던 이야기를 조금 바꿔서 했는데 요약해보면:

▪️Get used to not knowing the answer
▪️Don't race against tools. Learn to use them.
▪️Follow your own curiosity. No job is safe forever.
   ▪️Try things and notice what you enjoy.
▪️Find a problem, build a fix, and show it to people
▪️Take small jobs seriously. Work and learn.
▪️Go outside. Join meetups, study groups, and local events.

부모님들께 드린 말씀은:

▪️Don't decide for them.
▪️Be there when they ask.

쉽지 않은 시기인 듯 하다. 행사를 준비해주신 분들과 와주신 분들께 감사!`;

test('▪️ 목록으로 강연을 요약한 사람 글은 사람 쪽 (오탐 방지)', () => {
  const r = analyze(KO_TALK_RECAP);
  assert.equal(r.label, 'human', JSON.stringify(r));
  const ids = r.reasons.map((x) => x.id);
  assert.ok(!ids.includes('emoji-bullets'), '단순 글머리 기호는 이모지 목록이 아니다');
  assert.ok(!ids.includes('short-paragraphs'), '목록 줄은 짧은 줄로 세지 않는다');
});

test('장식 이모지 목록은 여전히 신호로 잡는다', () => {
  const r = analyze(`이번 프로젝트에서 팀이 함께 만든 변화를 정리해 보았습니다. 모두 고생 많으셨습니다.\n\n✅ 배포 시간 단축\n🚀 신규 기능 출시\n💡 회의 문화 개선`);
  assert.ok(r.reasons.some((x) => x.id === 'emoji-bullets'), JSON.stringify(r));
});

const FORMAT_ONLY = `Notes from the spring release week
We shipped the new billing page
Support tickets went down a little
The search index was rebuilt twice
Two people joined from the data team
Next week we start on the mobile app
✅ Billing, search, and login
✅ Docs, tests, and alerts
🚀 Old page → new page
🚀 Old index → new index
💡 Slow job → fast job`;

test('서식 신호만으로는 "AI 문체 강함"이 되지 않는다', () => {
  const r = analyze(FORMAT_ONLY);
  assert.ok(r.points > 3.95, `상한이 없으면 65점을 넘는 글이어야 한다: ${JSON.stringify(r)}`);
  assert.equal(r.label, 'mixed', JSON.stringify(r));
});

test('서식 신호에 상투적 표현이 더해지면 "AI 문체 강함"이 된다', () => {
  const r = analyze(`${FORMAT_ONLY}\nThis is a game-changer`);
  assert.equal(r.label, 'ai', JSON.stringify(r));
});
