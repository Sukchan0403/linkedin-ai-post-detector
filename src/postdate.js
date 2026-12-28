/*
 * LinkedIn 글 번호(urn:li:activity:…)에서 올린 시각을 읽는다. 번호의 앞부분이 1970년부터의 밀리초다.
 * ChatGPT 공개(2022-11-30) 전 글은 사람이 쓴 글로 볼 수 있어서, 여기서 "AI 의심"이 나오면 오탐이다.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AIPostDate = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const BEFORE_CHATGPT = Date.UTC(2022, 10, 1);
  const ID = /(?:activity|share|ugcPost)(?::|%3A|-)(\d{18,20})(?!\d)/gi;

  // 번호가 여러 개면 가장 최근 시각. 요즘 글이 옛날 글을 공유한 경우를 옛날 글로 세지 않는다.
  function postedAt(value) {
    const times = [...String(value || '').matchAll(ID)]
      .map((m) => Number(BigInt(m[1]) >> 22n))
      .filter((t) => t > Date.UTC(2003, 0, 1) && t < Date.now() + 86400000);
    return times.length ? Math.max(...times) : null;
  }

  // 화면에 적힌 "4년 •", "2개월 전", "3w • Edited" 에서 대략의 시각을 구한다. 날짜 표시가 아니면 null.
  // "4년" 은 4년 0개월~11개월이라 가운데 값으로 잡는다. 그래서 경계에 걸친 글은 몇 달 틀릴 수 있다.
  const DAY = 86400000;
  const UNITS = [
    [/^(년|yrs?|y)$/i, 365.25 * DAY], [/^(개월|달|mos?)$/i, 30.4 * DAY], [/^(주|w|wks?)$/i, 7 * DAY],
    [/^(일|d)$/i, DAY], [/^(시간|h|hrs?)$/i, DAY / 24], [/^(분|m|mins?|초|s)$/i, 0],
  ];
  const AGE = /^\s*(\d{1,2})\s*(년|개월|달|주|일|시간|분|초|yrs?|y|mos?|wks?|w|d|hrs?|h|mins?|m|s)(\s*(전|ago))?\s*([•·∙].*)?$/is;

  function ageToTime(label, now = Date.now()) {
    const m = String(label || '').match(AGE);
    if (!m) return null;
    const size = UNITS.find(([re]) => re.test(m[2]))[1];
    return Math.round(now - (Number(m[1]) + 0.5) * size);
  }

  // 저장된 판정 결과에서 옛날 한국어 글(모델이 판단한 글)만 센다
  function countOld(results) {
    const out = { total: 0, ai: 0, undated: 0 };
    for (const [id, r] of Object.entries(results)) {
      if (r.engine !== 'model') continue;
      const at = r.postedAt ?? postedAt(id);
      if (at === null) out.undated++;
      else if (at < BEFORE_CHATGPT) {
        out.total++;
        if (r.label === 'ai') out.ai++;
      }
    }
    return out;
  }

  return { postedAt, ageToTime, countOld, BEFORE_CHATGPT };
});
