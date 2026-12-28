/*
 * 학습한 모델(models/baseline.json)로 브라우저에서 점수를 낸다.
 * scikit-learn TfidfVectorizer(analyzer="char_wb", sublinear_tf, l2) + LogisticRegression 과 같은 계산.
 * Python 쪽 기준 구현: scripts/check_model.py 의 JsonModel. 두 점수가 같은지는 check_model.py 가 검사한다.
 *
 * 주의: 한글·이모지를 글자 단위로 다루려고 Array.from 으로 자른다 (JS 문자열은 UTF-16).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AIPostModel = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  // Python str.split() 이 나누는 공백 (유니코드 공백 + 구분 제어문자)
  const SPLIT = /[\s\x1c-\x1f\x85]+/u;

  function create(model) {
    const pp = model.preprocess;
    const strip = pp.strip_regex ? new RegExp(pp.strip_regex, 'gu') : null;
    const ending = new RegExp(pp.ending_regex, 'gu');
    const [lo, hi] = model.ngram_range;
    const { vocab, idf, coef, intercept } = model;

    function preprocess(text) {
      if (strip) text = text.replace(strip, ' ');
      if (pp.lowercase) text = text.toLowerCase();
      return text.replace(ending, (_, stem) => stem + pp.ending_token);
    }

    // sklearn _char_wb_ngrams 와 같은 순서·규칙
    function* ngrams(text) {
      for (const word of preprocess(text).split(SPLIT)) {
        if (!word) continue;
        const w = [' ', ...Array.from(word), ' '];
        for (let n = lo; n <= hi; n++) {
          let offset = 0;
          yield w.slice(offset, offset + n).join('');
          while (offset + n < w.length) {
            offset += 1;
            yield w.slice(offset, offset + n).join('');
          }
          if (offset === 0) break;
        }
      }
    }

    // n-gram 마다 점수에 더한 값. weights: n-gram 번호 → 한 번 나올 때의 값
    function weigh(text) {
      const tf = new Map();
      for (const g of ngrams(text)) {
        const i = vocab[g];
        if (i !== undefined) tf.set(i, (tf.get(i) || 0) + 1);
      }
      let norm = 0;
      const vec = [];
      for (const [i, c] of tf) {
        const v = (1 + Math.log(c)) * idf[i];
        vec.push([i, v]);
        norm += v * v;
      }
      norm = Math.sqrt(norm) || 1;
      let z = intercept;
      const weights = new Map();
      for (const [i, v] of vec) {
        const value = (v / norm) * coef[i];
        z += value;
        weights.set(i, value / tf.get(i));
      }
      return { z, weights };
    }

    function score(text) {
      return 1 / (1 + Math.exp(-weigh(text).z));
    }

    // 문장마다 점수를 얼마나 올렸는지(+는 AI 쪽). 모두 더하고 intercept 를 더하면 전체 점수가 된다.
    function explain(text) {
      const { weights } = weigh(text);
      return text.split(/(?<=[.!?…])\s+|\n+/).filter((s) => s.trim()).map((s) => {
        let value = 0;
        for (const g of ngrams(s)) value += weights.get(vocab[g]) || 0;
        return { text: s.trim(), value };
      });
    }

    return { score, explain, preprocess };
  }

  return { create };
});
