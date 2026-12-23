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

chrome.storage.onChanged.addListener(render);
render();
