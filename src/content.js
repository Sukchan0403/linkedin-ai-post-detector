/*
 * LinkedIn 피드에서 사용자가 보고 있는 글에 AI 문체 배지를 붙인다.
 * 읽기만 한다: 좋아요·댓글 등 어떤 동작도 대신 하지 않는다.
 */
(() => {
  'use strict';

  const D = globalThis.AIPostDetector;
  if (!D) return;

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
  const FALLBACK_EXCLUDE = '.aipd, [contenteditable="true"], [role="textbox"], header, nav, aside, form';
  const MIN_TEXT = 60; // 이보다 짧은 텍스트 조각은 본문 후보로 보지 않는다
  const MAX_TEXT = 6000; // LinkedIn 글 최대 길이(3000자)보다 크면 본문이 아니라 큰 컨테이너

  const MAX_STORED = 3000;
  const state = new WeakMap(); // text element → { length, badge }
  const stats = { selectorHits: 0, fallbackHits: 0, badges: 0, lastScan: null };
  let enabled = true;
  let pendingResults = {};
  let flushTimer = null;

  // ── 저장 ─────────────────────────────────────────────

  function saveResult(id, result) {
    pendingResults[id] = { score: result.score, label: result.label, at: Date.now() };
    clearTimeout(flushTimer);
    flushTimer = setTimeout(flushResults, 1000);
  }

  async function flushResults() {
    const batch = pendingResults;
    pendingResults = {};
    const { results = {} } = await chrome.storage.local.get('results');
    Object.assign(results, batch);
    const ids = Object.keys(results);
    if (ids.length > MAX_STORED) {
      ids
        .sort((a, b) => results[a].at - results[b].at)
        .slice(0, ids.length - MAX_STORED)
        .forEach((id) => delete results[id]);
    }
    await chrome.storage.local.set({ results });
  }

  async function saveFeedback(id, text, result, verdict) {
    const { feedback = [] } = await chrome.storage.local.get('feedback');
    feedback.push({
      id,
      verdict, // 'correct' | 'wrong'
      score: result.score,
      label: result.label,
      reasons: result.reasons.map((r) => r.id),
      text: text.slice(0, 2000),
      at: Date.now(),
    });
    await chrome.storage.local.set({ feedback: feedback.slice(-1000) });
  }

  // ── DOM ──────────────────────────────────────────────

  function postId(post, text) {
    const urn = post.getAttribute('data-urn') || post.getAttribute('data-id');
    if (urn) return urn;
    let h = 0;
    for (let i = 0; i < Math.min(text.length, 300); i++) h = (h * 31 + text.charCodeAt(i)) | 0;
    return `text:${h}`;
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
    pill.textContent =
      result.label === 'short'
        ? `🤖 ${D.LABELS.short}`
        : `🤖 ${result.score}% · ${D.LABELS[result.label]}`;
    pill.title = '눌러서 근거 보기';
    badge.append(pill);

    if (result.label === 'short') return;

    const panel = el('div', 'aipd__panel');
    panel.hidden = true;

    if (result.reasons.length) {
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
      el('p', 'aipd__note', '문체 패턴 기반 추정입니다. AI가 썼다는 증거가 아닙니다.'),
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
    const root = document.querySelector('main') || document.body;
    const known = [...targets.keys()];
    for (const node of root.querySelectorAll(FALLBACK_TEXT_SELECTORS)) {
      if (node.closest(FALLBACK_EXCLUDE)) continue;
      const len = textLength(node);
      if (len < MIN_TEXT || len > MAX_TEXT) continue;
      if (hasFallbackAncestor(node, root)) continue; // 가장 바깥 본문 덩어리만
      if (known.some((k) => k === node || k.contains(node) || node.contains(k))) continue;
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

  function processPost(textEl, post) {
    const text = textEl.innerText || '';
    const prev = state.get(textEl);
    // "더보기"를 눌러 본문이 늘어났을 때만 다시 분석
    if (prev && prev.badge.isConnected && Math.abs(prev.length - text.length) < 20) return;

    const result = D.analyze(text);
    const id = postId(post, text);

    let badge = prev && prev.badge;
    if (!badge || !badge.isConnected) {
      badge = el('div');
      textEl.parentElement.insertBefore(badge, textEl);
    }
    renderBadge(badge, id, text, result);
    state.set(textEl, { length: text.length, badge });

    if (result.label !== 'short') saveResult(id, result);
  }

  function scan() {
    if (!enabled) return;
    findTargets().forEach((post, textEl) => processPost(textEl, post));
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
      sendResponse({ ...stats, enabled, url: location.pathname });
    }
  });

  // ── 시작 ─────────────────────────────────────────────

  chrome.storage.local.get({ enabled: true }).then((s) => {
    enabled = s.enabled;
    scan();
    console.info('[AI Post Detector] 실행 중', { ...stats });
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
