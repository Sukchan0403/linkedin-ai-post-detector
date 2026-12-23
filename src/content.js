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
  ].join(',');

  const MAX_STORED = 3000;
  const state = new WeakMap(); // post element → { length, badge }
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

  function processPost(post) {
    if (isNestedPost(post)) return;
    const textEl = post.querySelector(TEXT_SELECTORS);
    if (!textEl) return;

    const text = textEl.innerText || '';
    const prev = state.get(post);
    // "더보기"를 눌러 본문이 늘어났을 때만 다시 분석
    if (prev && Math.abs(prev.length - text.length) < 20) return;

    const result = D.analyze(text);
    const id = postId(post, text);

    let badge = prev && prev.badge;
    if (!badge || !badge.isConnected) {
      badge = el('div');
      textEl.parentElement.insertBefore(badge, textEl);
    }
    renderBadge(badge, id, text, result);
    state.set(post, { length: text.length, badge });

    if (result.label !== 'short') saveResult(id, result);
  }

  function scan() {
    if (!enabled) return;
    document.querySelectorAll(POST_SELECTORS).forEach(processPost);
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
    document.querySelectorAll(POST_SELECTORS).forEach((p) => state.delete(p));
  }

  // ── 시작 ─────────────────────────────────────────────

  chrome.storage.local.get({ enabled: true }).then((s) => {
    enabled = s.enabled;
    scan();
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
