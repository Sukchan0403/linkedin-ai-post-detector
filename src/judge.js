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

  // model: AIPostModel.create() 결과 또는 null, threshold: 모델 JSON 의 기준점
  function judge(raw, model, threshold = 0.5) {
    const rules = D.analyze(raw);
    const text = D.normalize(raw);
    const base = { reasons: rules.reasons, ruleScore: rules.score, modelScore: null };
    if (model && D.hangulRatio(text) > 0.3) {
      if (text.length < MODEL_MIN_CHARS) return { ...base, label: 'short', engine: 'model' };
      const modelScore = model.score(text);
      const label = modelScore >= threshold ? 'ai' : 'none';
      return { ...base, label, engine: 'model', modelScore, sentences: label === 'ai' ? topSentences(model, text) : [] };
    }
    const label = rules.label === 'short' || rules.label === 'ai' ? rules.label : 'none';
    return { ...base, label, engine: 'rules' };
  }

  return { judge, LABELS, MODEL_MIN_CHARS };
});
