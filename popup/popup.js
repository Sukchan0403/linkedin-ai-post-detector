const $ = (id) => document.getElementById(id);

async function render() {
  const { results = {}, feedback = [], enabled = true } = await chrome.storage.local.get([
    'results',
    'feedback',
    'enabled',
  ]);

  $('enabled').checked = enabled !== false;

  const list = Object.values(results);
  const count = { ai: 0, mixed: 0, human: 0 };
  let sum = 0;
  for (const r of list) {
    count[r.label] = (count[r.label] || 0) + 1;
    sum += r.score;
  }
  const total = list.length;
  const pct = (n) => (total ? Math.round((n / total) * 100) : 0);

  $('total').textContent = total;
  $('avg').textContent = total ? Math.round(sum / total) : '–';
  $('ai').textContent = count.ai;
  $('mixed').textContent = count.mixed;
  $('human').textContent = count.human;
  $('feedback').textContent = feedback.length;
  $('aiRatio').textContent = total ? `${pct(count.ai)}%` : '–';

  $('barAi').style.width = `${pct(count.ai)}%`;
  $('barMixed').style.width = `${pct(count.mixed)}%`;
  $('barHuman').style.width = `${pct(count.human)}%`;
}

$('enabled').addEventListener('change', (e) => {
  chrome.storage.local.set({ enabled: e.target.checked });
});

$('reset').addEventListener('click', async () => {
  if (!confirm('분석 결과와 피드백을 모두 지울까요?')) return;
  await chrome.storage.local.remove(['results', 'feedback']);
  render();
});

$('export').addEventListener('click', async () => {
  const data = await chrome.storage.local.get(['results', 'feedback']);
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `ai-post-detector-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
});

function setStatus(kind, text) {
  const s = $('status');
  s.className = `status status--${kind}`;
  s.textContent = text;
}

// 현재 탭에서 확장이 돌고 있는지, 글을 몇 개 찾았는지 확인
async function checkStatus() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) return setStatus('off', '현재 탭을 찾을 수 없습니다.');
  try {
    const st = await chrome.tabs.sendMessage(tab.id, { type: 'aipd:status' });
    const found = st.selectorHits + st.fallbackHits;
    if (!st.enabled) return setStatus('warn', '꺼져 있습니다. 오른쪽 위 "켜기"를 체크하세요.');
    if (!found) {
      return setStatus(
        'warn',
        `실행 중이지만 이 화면에서 글 본문을 찾지 못했습니다 (${st.url}). 피드를 조금 스크롤해 보세요. 계속 0이면 LinkedIn 화면 구조가 바뀐 것입니다.`,
      );
    }
    setStatus(
      'ok',
      `✅ 실행 중 · 이 화면에서 글 ${found}개 감지, 배지 ${st.badges}개` +
        (st.fallbackHits ? ` (대체 탐지 ${st.fallbackHits}개)` : ''),
    );
  } catch {
    setStatus(
      'off',
      '이 탭에서는 확장이 실행되고 있지 않습니다. LinkedIn 탭이라면 새로고침(⌘R) 후 다시 열어 보세요.',
    );
  }
}

chrome.storage.onChanged.addListener(render);
render();
checkStatus();
