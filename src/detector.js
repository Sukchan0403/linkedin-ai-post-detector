/*
 * AI 문체 판별 엔진 (규칙 기반)
 *
 * "AI가 썼다/안 썼다"를 단정하지 않는다. 글에서 AI 글에 흔한 패턴(+)과
 * 사람 글에 흔한 패턴(-)을 찾아 점수(0~100)와 근거를 함께 돌려준다.
 *
 * 브라우저(content script, playground)에서는 globalThis.AIPostDetector 로,
 * Node(테스트)에서는 require() 로 쓴다.
 */
(function (root) {
  'use strict';

  // 한글은 글자당 정보량이 많아 더 짧아도 판단할 수 있다.
  const MIN_CHARS = 120;
  const MIN_CHARS_KO = 60;

  function minChars(korean) {
    return korean ? MIN_CHARS_KO : MIN_CHARS;
  }

  // 점수 변환: points → 0~100. points 0 ≈ 12점, 3 ≈ 50점, 6 ≈ 88점.
  const LOGISTIC_CENTER = 3;
  const LOGISTIC_SCALE = 1.5;

  const THRESHOLD_AI = 65;
  const THRESHOLD_MIXED = 40;

  const STOCK_PHRASES_EN = [
    /\bI'?m (thrilled|excited|humbled|honou?red|delighted) to\b/i,
    /\bhere'?s the thing\b/i,
    /\bhere'?s what I (learned|discovered|realized)\b/i,
    /\blet that sink in\b/i,
    /\bgame[- ]changer\b/i,
    /\bdelve\b/i,
    /\bin today'?s (fast[- ]paced|ever[- ]changing|digital)\b/i,
    /\b(unlock|unleash)(ing)? (the|your) (full )?(potential|power)\b/i,
    /\bnavigat(e|ing) the (complex|ever|evolving)?\s?\w* ?landscape\b/i,
    /\b(rich )?tapestry\b/i,
    /\ba testament to\b/i,
    /\bat the end of the day\b/i,
    /\bmoving the needle\b/i,
    /\b(key|main) takeaways?\b/i,
    /\bthe (secret|truth) is\b/i,
    /\bfollow (me )?for more\b/i,
    /\b(♻️\s*)?repost (this )?if\b/i,
    /\bstop scrolling\b/i,
    /\bthis changes everything\b/i,
    /\bfoster(ing)? (a )?(culture|growth|collaboration)\b/i,
    /\bembrace the journey\b/i,
    /\bseamless(ly)?\b/i,
  ];

  const STOCK_PHRASES_KO = [
    /결론부터 말(하면|씀드리면)/,
    /한 가지 확실한 (건|것은)/,
    /게임 ?체인저/,
    /여러분은 어떻게 생각하시나요/,
    /(이|그) 경험을 통해 (배운|깨달은)/,
    /(성장|배움)의 여정/,
    /핵심은 바로/,
    /진짜 (중요한|핵심은)/,
    /다음과 같습니다/,
    /가장 중요한 (교훈|인사이트)/,
    /끊임없이 (성장|도전)/,
    /팔로우(하시고| 하시고)/,
    /도움이 되셨다면/,
  ];

  const CASUAL_EN = /\b(lol|lmao|haha+|tbh|idk|imo|gonna|wanna|kinda|sorta|ugh)\b/gi;
  const CASUAL_KO = /(ㅋㅋ|ㅎㅎ|ㅠㅠ|ㅜㅜ|;;|ㄷㄷ|ㅇㅇ)/g;

  // 사람도 흔히 쓰는 단순 글머리 기호와 번호 목록. AI 신호로 보지 않는다.
  const PLAIN_BULLET = /^\s*([•▪▫◾◽◼◻■□●○◆◇◦‣∙·]\uFE0F?|[-*]\s|\d{1,2}[.)]\s)/u;
  const LINE_START_EMOJI = /^\s*(\p{Extended_Pictographic}|[→➡✔✓✅►▶🔹🔸👉]|\d\uFE0F?\u20E3)/u;

  function isEmojiBullet(line) {
    return !PLAIN_BULLET.test(line) && LINE_START_EMOJI.test(line);
  }

  function isListLine(line) {
    return PLAIN_BULLET.test(line) || LINE_START_EMOJI.test(line);
  }

  // 목록·짧은 줄 같은 서식은 사람도 쓴다. 아래 문장 신호가 이만큼은 있어야 "AI 문체 강함"이 된다.
  const WORDING_RULES = new Set([
    'stock-phrases',
    'not-x-but-y',
    'rhetorical-qa',
    'engagement-ending',
    'ko-hedge',
    'ko-speculative-ending',
    'link-in-comment',
    'ko-news-digest',
  ]);
  const MIN_WORDING_POINTS = 0.9;

  function normalize(raw) {
    return String(raw || '')
      .replace(/\r/g, '')
      // LinkedIn 이 붙이는 "더보기" 꼬리
      .replace(/(…|\.\.\.)\s*(see more|more|더 ?보기)\s*$/i, '')
      // LinkedIn innerText 에서 해시태그가 "hashtag\n#foo" 로 나오는 경우
      .replace(/hashtag\s*\n?\s*#/gi, '#')
      .replace(/[ \t]+/g, ' ')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }

  function splitLines(text) {
    return text.split('\n').map((l) => l.trim()).filter(Boolean);
  }

  function splitSentences(text) {
    return text
      .split(/(?<=[.!?。])\s+|\n+/)
      .map((s) => s.trim())
      .filter((s) => s.length >= 2);
  }

  function countMatches(text, regex) {
    const flags = regex.flags.includes('g') ? regex.flags : regex.flags + 'g';
    return (text.match(new RegExp(regex.source, flags)) || []).length;
  }

  function hangulRatio(text) {
    const letters = text.match(/[\p{L}]/gu) || [];
    if (!letters.length) return 0;
    const hangul = text.match(/[가-힣]/g) || [];
    return hangul.length / letters.length;
  }

  function coefficientOfVariation(nums) {
    if (nums.length < 2) return null;
    const mean = nums.reduce((a, b) => a + b, 0) / nums.length;
    if (!mean) return null;
    const variance = nums.reduce((a, b) => a + (b - mean) ** 2, 0) / nums.length;
    return Math.sqrt(variance) / mean;
  }

  function quote(list, max = 3) {
    const shown = list.slice(0, max).map((s) => `"${s}"`).join(', ');
    return list.length > max ? `${shown} 외 ${list.length - max}개` : shown;
  }

  /*
   * 각 규칙은 { id, run(ctx) } 형태. run 은 null(해당 없음) 또는
   * { points, reason } 을 돌려준다. points 가 음수면 사람 글 신호.
   */
  const RULES = [
    {
      id: 'stock-phrases',
      run({ text }) {
        const found = [];
        for (const re of [...STOCK_PHRASES_EN, ...STOCK_PHRASES_KO]) {
          const m = text.match(re);
          if (m) found.push(m[0]);
        }
        if (!found.length) return null;
        return {
          points: Math.min(found.length * 1.2, 4),
          reason: `상투적 표현: ${quote(found)}`,
        };
      },
    },
    {
      id: 'not-x-but-y',
      run({ text }) {
        const patterns = [
          /\b(it'?s|this is|that'?s|success is|leadership is)\s+not\s+(just\s+)?(about\s+)?[^.!?\n]{1,50}[.,;—–-]\s*(it'?s|this is|that'?s)\b/gi,
          /\bnot\s+(just|only)\s+[^.!?\n]{1,50},?\s+but\s+(also\s+)?/gi,
          /\bisn'?t\s+(just\s+)?about\s+[^.!?\n]{1,50}[.,;—–-]\s*(it'?s|it is)\b/gi,
          /(단순히|그저|단지)\s?[^.!?\n]{1,30}(이|가)?\s?아니(라|다)/g,
          /[^.!?\n]{1,30}(이|가) 아닙니다\.\s*[^.!?\n]{1,40}입니다/g,
        ];
        const hits = patterns.reduce((n, re) => n + countMatches(text, re), 0);
        if (!hits) return null;
        return {
          points: Math.min(hits * 1.3, 2.6),
          reason: `"X가 아니라 Y다" 대조 구조 ${hits}회`,
        };
      },
    },
    {
      id: 'rhetorical-qa',
      run({ text }) {
        const patterns = [
          /\bthe (result|answer|truth|kicker|lesson|best part|catch|twist|problem|reason)\?/gi,
          /\b(why|how) does this matter\?/gi,
          /(결과는|이유는|핵심은|정답은|비결은|문제는)\?/g,
        ];
        const hits = patterns.reduce((n, re) => n + countMatches(text, re), 0);
        if (!hits) return null;
        return {
          points: Math.min(hits * 1.0, 2),
          reason: `스스로 묻고 답하는 문장("The result?" 류) ${hits}회`,
        };
      },
    },
    {
      id: 'em-dash',
      run({ text }) {
        const n = (text.match(/—/g) || []).length;
        if (n < 2) return null;
        return {
          points: n >= 4 ? 1.8 : 1.0,
          reason: `em dash(—) ${n}회`,
        };
      },
    },
    {
      id: 'short-paragraphs',
      run({ lines }) {
        // 목록은 원래 줄이 짧으므로 빼고 센다
        const prose = lines.filter((l) => !isListLine(l));
        if (prose.length < 6) return null;
        const short = prose.filter((l) => l.length <= 90).length;
        const ratio = short / prose.length;
        if (ratio < 0.75) return null;
        return {
          points: 1.4,
          reason: `한두 문장짜리 짧은 줄이 반복됨 (${prose.length}줄 중 ${short}줄)`,
        };
      },
    },
    {
      id: 'emoji-bullets',
      run({ lines }) {
        const n = lines.filter(isEmojiBullet).length;
        if (n < 3) return null;
        return {
          points: n >= 5 ? 1.8 : 1.3,
          reason: `이모지/화살표로 시작하는 목록 ${n}줄`,
        };
      },
    },
    {
      id: 'engagement-ending',
      run({ lines }) {
        const last = lines[lines.length - 1] || '';
        const tail = lines.slice(-3).join(' ');
        const bait = /(what do you think|thoughts\?|agree\?|how about you|what'?s your (take|experience)|drop (a|your) comment|comment below|어떻게 생각하시나요|여러분은|의견을? (남겨|들려)|댓글로)/i;
        if (bait.test(tail)) {
          return { points: 1.2, reason: '마지막에 댓글을 유도하는 질문' };
        }
        if (/\?\s*(#\S+\s*)*$/.test(last)) {
          return { points: 0.4, reason: '질문으로 끝남' };
        }
        return null;
      },
    },
    {
      id: 'rule-of-three',
      run({ text }) {
        const n = countMatches(
          text,
          /\b[\w'-]+(?: [\w'-]+)?, [\w'-]+(?: [\w'-]+)?,? (?:and|or) [\w'-]+/gi,
        );
        if (n < 2) return null;
        return { points: 0.8, reason: `"A, B, and C" 3개 나열 ${n}회` };
      },
    },
    {
      id: 'arrows',
      run({ text }) {
        const n = (text.match(/→|➡️?|⟶/g) || []).length;
        if (n < 2) return null;
        return { points: 0.6, reason: `화살표(→) ${n}회` };
      },
    },
    {
      id: 'uniform-sentences',
      run({ sentences }) {
        if (sentences.length < 6) return null;
        const cv = coefficientOfVariation(sentences.map((s) => s.length));
        if (cv === null) return null;
        if (cv < 0.35) return { points: 1.0, reason: '문장 길이가 지나치게 균일함' };
        if (cv < 0.45) return { points: 0.5, reason: '문장 길이가 다소 균일함' };
        if (cv > 0.9) return { points: -0.6, reason: '문장 길이가 들쭉날쭉함 (사람 글에 흔함)' };
        return null;
      },
    },
    {
      id: 'hashtag-block',
      run({ text }) {
        const n = (text.match(/(^|\s)#[\p{L}\p{N}_]+/gu) || []).length;
        if (n < 3) return null;
        return { points: 0.3, reason: `해시태그 ${n}개` };
      },
    },

    // ── 한국어 뉴스 요약형 AI 글 ────────────────────────
    {
      id: 'ko-hedge',
      run({ text, korean }) {
        if (!korean) return null;
        const patterns = [
          /다만[,\s][^.!?\n]{2,60}(아니|않|수 있|필요|주의)/g,
          /물론[,\s][^.!?\n]{2,50}(지만|겠지만|으나)/g,
          /(그대로|곧바로|단정)[^.!?\n]{0,15}(볼 수는|보기는|하기는) (없|어렵)/g,
        ];
        const hits = patterns.reduce((n, re) => n + countMatches(text, re), 0);
        if (!hits) return null;
        return {
          points: Math.min(hits * 0.9, 1.5),
          reason: `"다만 ~는 아니다" 식으로 한계를 덧붙이는 문장 ${hits}회`,
        };
      },
    },
    {
      id: 'ko-speculative-ending',
      run({ lines, korean }) {
        if (!korean) return null;
        const tail = lines.slice(-3);
        const hit = tail.some((l) =>
          /(을까|일까|할까|될까|갈까|질까|있을까|없을까|올까|낼까)\?[\s️\p{Extended_Pictographic}]*$/u.test(l),
        );
        if (!hit) return null;
        return { points: 1.0, reason: '"~까?" 같은 추측형 질문으로 마무리' };
      },
    },
    {
      id: 'link-in-comment',
      run({ text }) {
        const re = [
          /(링크|원문|출처|자세한 (내용|건)|전문)[은는도]?\s?(첫\s?번?째?\s?)?댓글(에|로|란)/,
          /\blinks? (is |are )?in (the )?(first )?comments?\b/i,
        ];
        if (!re.some((r) => r.test(text))) return null;
        return { points: 1.0, reason: '링크를 본문 대신 댓글로 미룸 (노출용 패턴)' };
      },
    },
    {
      id: 'ko-news-digest',
      run({ text, korean }) {
        if (!korean) return null;
        const numbers = countMatches(text, /\d[\d,.·]*/g);
        if (numbers < 8) return null;
        const firstPerson = /(^|[\s"'(])(나는|난|내가|내 |나도|저는|전 |제가|제 |저도|우리)/.test(text);
        const reaction = /(대박|헐|미쳤|놀랐|신기|의외|솔직히|개인적으로|ㅋ|ㅎ|ㅠ|!)/.test(text);
        if (firstPerson || reaction) return null;
        return {
          points: 1.2,
          reason: `숫자 ${numbers}개를 나열하면서 글쓴이 본인의 생각·반응이 없음 (기사 요약형)`,
        };
      },
    },

    // ── 사람 글 신호 (음수) ─────────────────────────────
    {
      id: 'casual',
      run({ text }) {
        const found = new Set([
          ...(text.match(CASUAL_EN) || []).map((s) => s.toLowerCase()),
          ...(text.match(CASUAL_KO) || []),
        ]);
        if (!found.size) return null;
        return {
          points: -Math.min(found.size * 1.5, 3),
          reason: `구어체/인터넷 표현: ${quote([...found])}`,
        };
      },
    },
    {
      id: 'lowercase-i',
      run({ text, korean }) {
        if (korean) return null;
        const n = countMatches(text, /(^|[\s(])i(?=[\s',.!?])/gm);
        if (!n) return null;
        return { points: -0.8, reason: `소문자 "i" ${n}회 (대충 쓴 티)` };
      },
    },
    {
      id: 'repeated-punct',
      run({ text }) {
        const n = countMatches(text, /[!?]{2,}|\.{4,}/g);
        if (!n) return null;
        return { points: -0.6, reason: `"!!", "??" 같은 반복 문장부호 ${n}회` };
      },
    },
    {
      id: 'ko-informal-endings',
      run({ sentences, korean }) {
        if (!korean) return null;
        const informal = sentences.filter((s) =>
          /(음|함|임|듯|됨|ㅋ|ㅎ|ㅠ|요ㅋ|거든|잖아|더라|네)[.!?~]*$/.test(s),
        ).length;
        if (informal < 2) return null;
        return { points: -1.0, reason: `반말/음슴체 등 구어체 어미 ${informal}회` };
      },
    },
  ];

  function toScore(points) {
    return Math.round(100 / (1 + Math.exp(-(points - LOGISTIC_CENTER) / LOGISTIC_SCALE)));
  }

  function toLabel(score) {
    if (score >= THRESHOLD_AI) return 'ai';
    if (score >= THRESHOLD_MIXED) return 'mixed';
    return 'human';
  }

  function analyze(raw) {
    const text = normalize(raw);
    const korean = hangulRatio(text) > 0.3;
    if (text.length < minChars(korean)) {
      return { score: null, label: 'short', points: 0, reasons: [], length: text.length };
    }

    const ctx = {
      text,
      lines: splitLines(text),
      sentences: splitSentences(text),
      korean,
    };

    let points = 0;
    let wordingPoints = 0;
    const reasons = [];
    for (const rule of RULES) {
      const r = rule.run(ctx);
      if (!r) continue;
      points += r.points;
      if (WORDING_RULES.has(rule.id)) wordingPoints += r.points;
      reasons.push({ id: rule.id, points: Math.round(r.points * 10) / 10, text: r.reason });
    }
    reasons.sort((a, b) => Math.abs(b.points) - Math.abs(a.points));

    let score = toScore(points);
    if (wordingPoints < MIN_WORDING_POINTS) score = Math.min(score, THRESHOLD_AI - 1);
    return {
      score,
      label: toLabel(score),
      points: Math.round(points * 10) / 10,
      reasons,
      length: text.length,
    };
  }

  const LABELS = {
    ai: 'AI 문체 강함',
    mixed: '애매함',
    human: '사람 문체',
    short: '너무 짧음',
  };

  const api = { analyze, normalize, hangulRatio, LABELS, MIN_CHARS, THRESHOLD_AI, THRESHOLD_MIXED };

  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.AIPostDetector = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
