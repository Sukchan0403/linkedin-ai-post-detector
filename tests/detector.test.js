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
