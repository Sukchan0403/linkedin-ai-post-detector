const $ = (id) => document.getElementById(id);

async function render() {
  const { results = {}, feedback = [], enabled = true } = await chrome.storage.local.get([
    'results',
    'feedback',
    'enabled',
  ]);

  $('enabled').checked = enabled !== false;

  // engine 이 없는 것은 예전 점수 방식의 결과라 섞지 않는다
  const list = Object.values(results).filter((r) => r.engine);
  const total = list.length;
  const ai = list.filter((r) => r.label === 'ai').length;
  const ratio = total ? `${Math.round((ai / total) * 100)}%` : null;

  $('total').textContent = total;
  $('ai').textContent = ai;
  $('none').textContent = total - ai;
  $('feedback').textContent = feedback.length;
  $('aiRatio').textContent = ratio || '–';
  $('barAi').style.width = ratio || '0%';

  // ChatGPT 가 나오기 전 글에서 의심이 뜨면 오탐이다
  const old = AIPostDate.countOld(results);
  $('old').textContent =
    (old.total
      ? `2022년 11월 이전 한국어 글: ${old.total}개 중 ${old.ai}개 의심 (${((old.ai / old.total) * 100).toFixed(1)}%)`
      : '2022년 11월 이전 한국어 글: 아직 없음') +
    (old.undated ? ` · 날짜를 모르는 글 ${old.undated}개` : '');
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
        (st.fallbackHits ? ` (대체 탐지 ${st.fallbackHits}개)` : '') +
        (st.model ? ' · 학습 모델 사용' : ' · 모델 파일이 없어 규칙만 사용') +
        ` · 날짜 읽음 ${st.dated}/${st.analyzed}`,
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
