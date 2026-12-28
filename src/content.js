/*
 * LinkedIn 피드에서 사용자가 보고 있는 글에 AI 문체 배지를 붙인다.
 * 읽기만 한다: 좋아요·댓글 등 어떤 동작도 대신 하지 않는다.
 */
(() => {
  'use strict';

  const J = globalThis.AIPostJudge;
  if (!J) return;

  // LinkedIn DOM 은 자주 바뀐다. 셀렉터는 여기서만 관리한다.
  const POST_SELECTORS = [
    'div.feed-shared-update-v2',
    '[data-urn^="urn:li:activity:"]',
    '[data-id^="urn:li:activity:"]',
    'div[data-view-name="feed-full-update"]',
  ].join(',');

  const TEXT_SELECTORS = [
    '.update-components-text',
    '.feed-shared-inline-show-more-text',
    '.feed-shared-text',
    '[data-view-name="feed-commentary"]',
    '[data-test-id="main-feed-activity-card__commentary"]',
    '[data-testid="expandable-text-box"]',
  ].join(',');

  // 클래스명이 난독화돼 위 셀렉터가 안 맞을 때 쓰는 대체 탐지용.
  // 본문 텍스트는 보통 dir="ltr" 요소나 "더보기" 박스 안에 들어 있다.
  const FALLBACK_TEXT_SELECTORS = [
    '[data-testid="expandable-text-box"]',
    'span[dir="ltr"]',
    'div[dir="ltr"]',
    'p[dir="ltr"]',
  ].join(',');
  const FALLBACK_CONTAINER = '[data-urn], [data-id], [role="article"], [role="listitem"], [componentkey]';
  // 글 하나를 감싸는 상자. 이 안에서는 본문 하나만 고르고 나머지(댓글·인용 글)는 건너뛴다.
  // [componentkey] 는 피드 전체를 감싸기도 해서 여기에 넣지 않는다.
  const FALLBACK_POST = '[data-urn], [data-id], [role="article"], [role="listitem"]';
  // 대체 탐지는 글이 나오는 화면에서만 쓴다. 프로필 소개·채용 공고 등을 글로 착각하지 않게 한다.
  const FALLBACK_PATHS = /^\/(feed|posts|groups)(\/|$)|^\/in\/[^/]+\/recent-activity(\/|$)|^\/(company|school|showcase)\/[^/]+\/posts(\/|$)|^\/search\/results\/(content|all)(\/|$)/;
  const FALLBACK_EXCLUDE = '.aipd, [contenteditable="true"], [role="textbox"], header, nav, aside, form';
  const MIN_TEXT = 60; // 이보다 짧은 텍스트 조각은 본문 후보로 보지 않는다
  const MAX_TEXT = 6000; // LinkedIn 글 최대 길이(3000자)보다 크면 본문이 아니라 큰 컨테이너

  const MAX_STORED = 3000;
  const state = new WeakMap(); // text element → { id, text, badge }
  const stats = { selectorHits: 0, fallbackHits: 0, badges: 0, analyzed: 0, dated: 0, lastScan: null };
  let enabled = true;
  let ready = false; // 모델을 불러오기 전에는 배지를 붙이지 않는다
  let model = null;
  let threshold = 0.5;
  let pendingResults = {};
  let replacedIds = new Set(); // "더보기"로 늘어나기 전의 결과. 같은 글을 두 번 세지 않게 지운다
  let flushTimer = null;

  // ── 저장 ─────────────────────────────────────────────

  function saveResult(id, result, postedAt) {
    pendingResults[id] = { label: result.label, engine: result.engine, modelScore: result.modelScore, postedAt, at: Date.now() };
    clearTimeout(flushTimer);
    flushTimer = setTimeout(flushResults, 1000);
  }

  // 읽고-고쳐-쓰는 동안 다른 LinkedIn 탭이 끼어들어 서로의 저장을 덮어쓰지 않게 한다.
  function withStorageLock(fn) {
    return navigator.locks.request('aipd:storage', fn);
  }

  const flushResults = () => withStorageLock(async () => {
    const batch = pendingResults;
    const replaced = replacedIds;
    pendingResults = {};
    replacedIds = new Set();
    const { results = {} } = await chrome.storage.local.get('results');
    replaced.forEach((id) => delete results[id]);
    Object.assign(results, batch);
    const ids = Object.keys(results);
    if (ids.length > MAX_STORED) {
      ids
        .sort((a, b) => results[a].at - results[b].at)
        .slice(0, ids.length - MAX_STORED)
        .forEach((id) => delete results[id]);
    }
    await chrome.storage.local.set({ results });
  });

  const saveFeedback = (id, text, result, verdict) => withStorageLock(async () => {
    const { feedback = [] } = await chrome.storage.local.get('feedback');
    feedback.push({
      id,
      verdict, // 'correct' | 'wrong'
      label: result.label,
      engine: result.engine,
      modelScore: result.modelScore,
      ruleScore: result.ruleScore,
      reasons: result.reasons.map((r) => r.id),
      text: text.slice(0, 2000),
      at: Date.now(),
    });
    await chrome.storage.local.set({ feedback: feedback.slice(-1000) });
  });

  // ── DOM ──────────────────────────────────────────────

  function postId(post, text) {
    const urn = post.getAttribute('data-urn') || post.getAttribute('data-id');
    if (urn) return urn;
    let h = 0;
    for (let i = 0; i < Math.min(text.length, 300); i++) h = (h * 31 + text.charCodeAt(i)) | 0;
    return `text:${h}`;
  }

  // 본문 바로 위에 적힌 "4년 •" 같은 표시를 찾는다. 위로 올라가다 앞 글이 나오면 멈춘다.
  function shownTime(textEl, textEls) {
    for (let box = textEl.parentElement, i = 0; box && box !== document.body && i < 15; box = box.parentElement, i++) {
      const isBefore = (n) => Boolean(textEl.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_PRECEDING);
      if (textEls.some((t) => t !== textEl && box.contains(t) && isBefore(t))) return null;
      const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
      let found = null;
      for (let n = walker.nextNode(); n && isBefore(n); n = walker.nextNode()) {
        if (n.parentElement.closest('.aipd')) continue;
        found = globalThis.AIPostDate.ageToTime(n.data) ?? found; // 본문에 가장 가까운 것
      }
      if (found !== null) return found;
    }
    return null;
  }

  // 올린 시각. 글 번호 → 화면의 날짜 표시 → 상자 안 링크 순서로 찾는다.
  function postTime(post, id, textEl, textEls) {
    const own = globalThis.AIPostDate.postedAt(id);
    if (own !== null) return own;
    const shown = shownTime(textEl, textEls);
    if (shown !== null) return shown;
    const links = [...post.querySelectorAll('a[href]')].filter((a) => !a.closest('.aipd')).map((a) => a.getAttribute('href'));
    return globalThis.AIPostDate.postedAt([post.getAttribute('componentkey'), ...links].join(' '));
  }

  function isNestedPost(el) {
    return Boolean(el.parentElement && el.parentElement.closest(POST_SELECTORS));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function renderBadge(badge, id, text, result) {
    badge.replaceChildren();
    badge.className = `aipd aipd--${result.label}`;

    const pill = el('button', 'aipd__pill');
    pill.type = 'button';
    pill.textContent = `🤖 ${J.LABELS[result.label]}`;
    pill.title = '눌러서 자세히 보기';
    badge.append(pill);

    if (result.label === 'short') return;

    const panel = el('div', 'aipd__panel');
    panel.hidden = true;

    const verdict = result.engine === 'model'
      ? (result.label === 'ai' ? '학습 모델이 보기에 AI가 쓴 글과 비슷합니다.' : '학습 모델이 뚜렷한 AI 흔적을 찾지 못했습니다.')
      : (result.label === 'ai' ? 'AI 글에 흔한 문체 패턴이 많습니다.' : 'AI 글에 흔한 문체 패턴이 적습니다.');
    panel.append(el('p', 'aipd__verdict', verdict));

    if (result.sentences && result.sentences.length) {
      panel.append(el('p', 'aipd__sub', '모델 점수를 가장 많이 올린 문장'));
      for (const s of result.sentences) {
        panel.append(el('p', 'aipd__quote', s.length > 120 ? `“${s.slice(0, 120)}…”` : `“${s}”`));
      }
    }

    if (result.reasons.length) {
      if (result.engine === 'model') panel.append(el('p', 'aipd__sub', '참고할 문체 특징 (판단에는 쓰지 않음)'));
      const list = el('ul', 'aipd__reasons');
      for (const r of result.reasons) {
        const li = el('li', r.points < 0 ? 'aipd__reason aipd__reason--human' : 'aipd__reason');
        li.append(el('span', 'aipd__pts', `${r.points > 0 ? '+' : ''}${r.points}`), el('span', null, r.text));
        list.append(li);
      }
      panel.append(list);
    } else {
      panel.append(el('p', 'aipd__empty', '눈에 띄는 AI 문체 패턴이 없습니다.'));
    }

    panel.append(
      el('p', 'aipd__note', result.label === 'ai'
        ? '추정일 뿐, AI가 썼다는 증거가 아닙니다.'
        : 'AI가 쓴 글도 놓칠 수 있습니다. 사람이 썼다는 뜻이 아닙니다.'),
    );

    const fb = el('div', 'aipd__feedback');
    fb.append(el('span', null, '이 판정이'));
    for (const [verdict, label] of [['correct', '👍 맞음'], ['wrong', '👎 틀림']]) {
      const b = el('button', 'aipd__fb-btn', label);
      b.type = 'button';
      b.addEventListener('click', async (e) => {
        e.stopPropagation();
        await saveFeedback(id, text, result, verdict);
        fb.replaceChildren(el('span', null, '피드백 고마워요! 판별 규칙 개선에 씁니다.'));
      });
      fb.append(b);
    }
    panel.append(fb);
    badge.append(panel);

    pill.addEventListener('click', (e) => {
      e.stopPropagation();
      panel.hidden = !panel.hidden;
    });
  }

  function textLength(node) {
    return (node.textContent || '').trim().length;
  }

  // 1단계: 알려진 LinkedIn 구조로 찾기
  function findBySelectors(targets) {
    for (const post of document.querySelectorAll(POST_SELECTORS)) {
      if (isNestedPost(post)) continue;
      const textEl = post.querySelector(TEXT_SELECTORS);
      if (textEl && !textEl.closest('.aipd')) targets.set(textEl, post);
    }
  }

  function hasFallbackAncestor(node, root) {
    for (let a = node.parentElement; a && a !== root; a = a.parentElement) {
      if (a.matches(FALLBACK_TEXT_SELECTORS) && textLength(a) <= MAX_TEXT) return true;
    }
    return false;
  }

  // 2단계: 클래스명과 무관하게 "본문처럼 보이는 텍스트 덩어리" 찾기
  function findByFallback(targets) {
    if (!FALLBACK_PATHS.test(location.pathname)) return;
    const root = document.querySelector('main') || document.body;
    const known = [...targets.keys()];
    const done = new Set(targets.values()); // 이미 본문을 찾은 글 상자
    for (const node of root.querySelectorAll(FALLBACK_TEXT_SELECTORS)) {
      if (node.closest(FALLBACK_EXCLUDE)) continue;
      const len = textLength(node);
      if (len < MIN_TEXT || len > MAX_TEXT) continue;
      if (hasFallbackAncestor(node, root)) continue; // 가장 바깥 본문 덩어리만
      if (known.some((k) => k === node || k.contains(node) || node.contains(k))) continue;
      if ([...done].some((post) => post.contains(node))) continue; // 댓글·인용 글
      const box = node.closest(FALLBACK_POST);
      if (box) done.add(box);
      targets.set(node, node.closest(FALLBACK_CONTAINER) || node.parentElement);
    }
  }

  function findTargets() {
    const targets = new Map(); // text element → post element
    findBySelectors(targets);
    const bySelectors = targets.size;
    findByFallback(targets);
    stats.selectorHits = bySelectors;
    stats.fallbackHits = targets.size - bySelectors;
    return targets;
  }

  function processPost(textEl, post, textEls) {
    // 본문 대상이 더 큰 요소로 바뀌면 전에 붙인 배지가 안에 남는다. 배지 글자가 분석에 섞이지 않게 지운다.
    textEl.querySelectorAll('.aipd').forEach((b) => b.remove());
    const text = textEl.innerText || '';
    const id = postId(post, text);
    const prev = state.get(textEl);
    // "더보기"로 본문이 늘거나, LinkedIn 이 같은 요소를 다른 글에 재사용하면 다시 분석
    if (prev && prev.badge.isConnected && prev.id === id && prev.text === text) return;

    const result = J.judge(text, model, threshold);

    let badge = prev && prev.badge;
    if (!badge || !badge.isConnected) {
      badge = el('div');
      textEl.parentElement.insertBefore(badge, textEl);
    }
    renderBadge(badge, id, text, result);
    state.set(textEl, { id, text, badge });

    // "…더보기" 꼬리를 뺀 앞부분이 같으면 같은 글이 펼쳐진 것이다
    if (prev && prev.id !== id && text.startsWith(prev.text.slice(0, -15).trimEnd())) {
      delete pendingResults[prev.id];
      replacedIds.add(prev.id);
    }
    if (result.label === 'short') return;
    const at = postTime(post, id, textEl, textEls);
    if (!prev || prev.id !== id) {
      stats.analyzed++;
      if (at !== null) stats.dated++;
    }
    saveResult(id, result, at);
  }

  function scan() {
    if (!enabled || !ready) return;
    const targets = findTargets();
    const textEls = [...targets.keys()];
    targets.forEach((post, textEl) => processPost(textEl, post, textEls));
    stats.badges = document.querySelectorAll('.aipd').length;
    stats.lastScan = Date.now();
  }

  let scheduled = false;
  function scheduleScan() {
    if (scheduled) return;
    scheduled = true;
    setTimeout(() => {
      scheduled = false;
      scan();
    }, 400);
  }

  function removeAllBadges() {
    document.querySelectorAll('.aipd').forEach((b) => b.remove());
    stats.badges = 0;
  }

  // 팝업의 진단 요청에 응답
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === 'aipd:status') {
      sendResponse({ ...stats, enabled, model: Boolean(model), url: location.pathname });
    }
  });

  // ── 시작 ─────────────────────────────────────────────

  async function loadModel() {
    try {
      const data = await chrome.runtime.sendMessage({ type: 'aipd:model' });
      if (!data) return;
      model = globalThis.AIPostModel.create(data);
      threshold = data.threshold ?? 0.5;
    } catch (e) {
      console.warn('[AI Post Detector] 모델을 불러오지 못해 규칙만 씁니다', e);
    }
  }

  Promise.all([chrome.storage.local.get({ enabled: true }), loadModel()]).then(([s]) => {
    enabled = s.enabled;
    ready = true;
    scan();
    console.info('[AI Post Detector] 실행 중', { ...stats, model: Boolean(model) });
  });

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local' || !changes.enabled) return;
    enabled = changes.enabled.newValue !== false;
    if (enabled) scan();
    else removeAllBadges();
  });

  new MutationObserver(scheduleScan).observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
  });
})();
