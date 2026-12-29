/*
 * 배지에 쓸 최종 판단. 한국어 글은 학습 모델, 그 외(또는 모델이 없을 때)는 규칙 엔진으로 정한다.
 * 규칙이 찾은 특징은 어느 쪽이든 참고용으로 함께 돌려준다.
 *
 * label: 'ai'(의심) | 'none'(뚜렷한 흔적 없음, 사람이 썼다는 뜻이 아님) | 'short'
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./detector.js'));
  else root.AIPostJudge = factory(root.AIPostDetector);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (D) {
  'use strict';

  const MODEL_MIN_CHARS = 150; // 모델은 150자 이상 글로만 학습·시험했다 (train_wide.py)
  // 모델은 700자까지 자른 글로 학습했다. 긴 글은 700자 구간마다 점수를 내고 중간값을 쓴다.
  // 통째로 넣으면 원문 벨로그 사람 글 200개 중 3개를 의심했고, 구간 중간값은 1개였다 (2026-12-29).
  // 같은 계산: scripts/check_model.py 의 window_score
  const WINDOW = 700;
  const SENTENCE_END = /[.!?…~]+(?=\s|$)|[다요](?=\s|$)/gu;
  const LABELS = { ai: 'AI 문체 의심', none: '뚜렷한 흔적 없음', short: '너무 짧음' };

  // 점수를 가장 많이 올린 문장. 너무 짧은 조각은 봐도 이유를 알 수 없어 뺀다.
  function topSentences(model, text, max = 2) {
    if (!model.explain) return [];
    return model.explain(text)
      .filter((s) => s.value > 0 && s.text.length >= 10)
      .sort((a, b) => b.value - a.value)
      .slice(0, max)
      .map((s) => s.text);
  }

  // 글자(코드 포인트) n 개 안에서 마지막 문장 끝까지 자른다. 문장 끝이 없으면 n 글자에서 자른다.
  function cutAt(text, n) {
    const chars = Array.from(text);
    if (chars.length <= n) return text;
    const head = chars.slice(0, n).join('');
    let last = 0;
    for (const m of head.matchAll(SENTENCE_END)) last = m.index + m[0].length;
    return last ? head.slice(0, last) : head;
  }

  // 700자 구간들. 마지막에 남은 150자 미만 조각은 버린다 (모델이 판단하지 않는 길이).
  function windows(text) {
    const out = [];
    let rest = text;
    while (rest) {
      const piece = cutAt(rest, WINDOW);
      out.push(piece);
      rest = rest.slice(piece.length).trimStart();
      if (Array.from(rest).length < MODEL_MIN_CHARS) break;
    }
    return out;
  }

  function windowScore(model, text) {
    const s = windows(text).map((w) => model.score(w)).sort((a, b) => a - b);
    const k = s.length;
    return k % 2 ? s[(k - 1) / 2] : (s[k / 2 - 1] + s[k / 2]) / 2;
  }

  // model: AIPostModel.create() 결과 또는 null, threshold: 모델 JSON 의 기준점
  function judge(raw, model, threshold = 0.5) {
    const rules = D.analyze(raw);
    const text = D.normalize(raw);
    const base = { reasons: rules.reasons, ruleScore: rules.score, modelScore: null };
    if (model && D.hangulRatio(text) > 0.3) {
      if (text.length < MODEL_MIN_CHARS) return { ...base, label: 'short', engine: 'model' };
      const modelScore = windowScore(model, text);
      const label = modelScore >= threshold ? 'ai' : 'none';
      return { ...base, label, engine: 'model', modelScore, sentences: label === 'ai' ? topSentences(model, text) : [] };
    }
    const label = rules.label === 'short' || rules.label === 'ai' ? rules.label : 'none';
    return { ...base, label, engine: 'rules' };
  }

  return { judge, windows, windowScore, LABELS, MODEL_MIN_CHARS };
});
