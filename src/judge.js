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

  // model: AIPostModel.create() 결과 또는 null, threshold: 모델 JSON 의 기준점
  function judge(raw, model, threshold = 0.5) {
    const rules = D.analyze(raw);
    const text = D.normalize(raw);
    const base = { reasons: rules.reasons, ruleScore: rules.score, modelScore: null };
    if (model && D.hangulRatio(text) > 0.3) {
      if (text.length < MODEL_MIN_CHARS) return { ...base, label: 'short', engine: 'model' };
      const modelScore = model.score(text);
      return { ...base, label: modelScore >= threshold ? 'ai' : 'none', engine: 'model', modelScore };
    }
    const label = rules.label === 'short' || rules.label === 'ai' ? rules.label : 'none';
    return { ...base, label, engine: 'rules' };
  }

  return { judge, LABELS, MODEL_MIN_CHARS };
});
