#!/usr/bin/env node
/*
 * 판별기 평가: 라벨이 붙은 JSONL 들을 읽어 정확도 지표를 낸다.
 *
 *   node scripts/eval.js data/raw/velog_human.jsonl data/raw/ai_*.jsonl
 *
 * 각 줄은 { id, label: "human" | "ai", text, source?, generator?, style? } 형태.
 * 결과 요약은 콘솔에, 글별 점수는 data/reports/ 에 저장한다.
 */
const fs = require('node:fs');
const path = require('node:path');
const { analyze, THRESHOLD_AI, THRESHOLD_MIXED } = require('../src/detector.js');

function readJsonl(file) {
  return fs
    .readFileSync(file, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => ({ ...JSON.parse(line), file: path.basename(file) }));
}

// ROC AUC: 무작위 AI 글이 무작위 사람 글보다 점수가 높을 확률
function auc(rows) {
  const ai = rows.filter((r) => r.label === 'ai').map((r) => r.score);
  const human = rows.filter((r) => r.label === 'human').map((r) => r.score);
  if (!ai.length || !human.length) return null;
  let wins = 0;
  for (const a of ai) for (const h of human) wins += a > h ? 1 : a === h ? 0.5 : 0;
  return wins / (ai.length * human.length);
}

function confusion(rows, threshold) {
  let tp = 0, fp = 0, tn = 0, fn = 0;
  for (const r of rows) {
    const predAi = r.score >= threshold;
    if (r.label === 'ai') predAi ? tp++ : fn++;
    else predAi ? fp++ : tn++;
  }
  const precision = tp + fp ? tp / (tp + fp) : 0;
  const recall = tp + fn ? tp / (tp + fn) : 0;
  return {
    threshold,
    accuracy: (tp + tn) / rows.length,
    precision,
    recall,
    f1: precision + recall ? (2 * precision * recall) / (precision + recall) : 0,
    falsePositiveRate: fp + tn ? fp / (fp + tn) : 0,
    tp, fp, tn, fn,
  };
}

function histogram(rows, label) {
  const bins = new Array(10).fill(0);
  rows.filter((r) => r.label === label).forEach((r) => bins[Math.min(9, Math.floor(r.score / 10))]++);
  const max = Math.max(1, ...bins);
  return bins
    .map((n, i) => `  ${String(i * 10).padStart(2)}-${String(i * 10 + 9).padStart(2)} ${'█'.repeat(Math.round((n / max) * 30)).padEnd(30)} ${n}`)
    .join('\n');
}

const pct = (x) => (x == null ? '–' : `${(x * 100).toFixed(1)}%`);

function main() {
  const files = process.argv.slice(2);
  if (!files.length) {
    console.error('사용법: node scripts/eval.js <labeled.jsonl>...');
    process.exit(1);
  }

  const rows = files.flatMap(readJsonl).map((r) => {
    const res = analyze(r.text);
    return { ...r, score: res.score, predicted: res.label, reasons: res.reasons };
  });
  const scored = rows.filter((r) => r.score !== null);
  const skipped = rows.length - scored.length;

  const byLabel = (l) => scored.filter((r) => r.label === l).length;
  console.log(`\n평가 데이터: 사람 ${byLabel('human')}개 · AI ${byLabel('ai')}개 (너무 짧아 제외 ${skipped}개)\n`);

  console.log(`ROC AUC: ${auc(scored)?.toFixed(3) ?? '– (두 라벨이 모두 있어야 함)'}  (0.5 = 찍기, 1.0 = 완벽)\n`);

  for (const t of [THRESHOLD_MIXED, THRESHOLD_AI]) {
    const c = confusion(scored, t);
    console.log(
      `기준 ${t}점 이상을 AI로 볼 때 → 정확도 ${pct(c.accuracy)} · 정밀도 ${pct(c.precision)} · ` +
        `재현율 ${pct(c.recall)} · F1 ${pct(c.f1)} · 사람 글 오탐률 ${pct(c.falsePositiveRate)}`,
    );
  }

  console.log('\n사람 글 점수 분포');
  console.log(histogram(scored, 'human'));
  if (byLabel('ai')) {
    console.log('\nAI 글 점수 분포');
    console.log(histogram(scored, 'ai'));
  }

  // 생성 모델/문체별로 나눠 보기 (AI 글)
  const groups = {};
  for (const r of scored.filter((x) => x.label === 'ai')) {
    const key = [r.generator, r.style].filter(Boolean).join(' / ') || r.file;
    (groups[key] ||= []).push(r);
  }
  if (Object.keys(groups).length > 1) {
    console.log('\nAI 글 그룹별 탐지율 (65점 이상)');
    for (const [k, list] of Object.entries(groups)) {
      const hit = list.filter((r) => r.score >= THRESHOLD_AI).length;
      console.log(`  ${k.padEnd(40)} ${pct(hit / list.length)} (${hit}/${list.length})`);
    }
  }

  // 자주 걸리는 규칙 (사람 글에서 걸리면 오탐 원인)
  const ruleHits = (label) => {
    const m = {};
    scored.filter((r) => r.label === label).forEach((r) => r.reasons.forEach((x) => (m[x.id] = (m[x.id] || 0) + 1)));
    return Object.entries(m).sort((a, b) => b[1] - a[1]);
  };
  console.log('\n규칙별 발동 비율 (사람 글 / AI 글)');
  const h = Object.fromEntries(ruleHits('human'));
  const a = Object.fromEntries(ruleHits('ai'));
  const ids = [...new Set([...Object.keys(h), ...Object.keys(a)])];
  for (const id of ids.sort((x, y) => (a[y] || 0) - (a[x] || 0))) {
    console.log(`  ${id.padEnd(24)} 사람 ${pct((h[id] || 0) / (byLabel('human') || 1)).padStart(6)}   AI ${pct((a[id] || 0) / (byLabel('ai') || 1)).padStart(6)}`);
  }

  const worst = scored
    .filter((r) => r.label === 'human')
    .sort((x, y) => y.score - x.score)
    .slice(0, 5);
  console.log('\n점수가 가장 높게 나온 사람 글 (오탐 후보)');
  for (const r of worst) {
    console.log(`  ${String(r.score).padStart(3)}점  ${r.title || r.id}  — ${r.reasons.slice(0, 3).map((x) => x.id).join(', ')}`);
  }

  const outDir = path.join(__dirname, '..', 'data', 'reports');
  fs.mkdirSync(outDir, { recursive: true });
  const out = path.join(outDir, `eval-${new Date().toISOString().replace(/[:.]/g, '-')}.jsonl`);
  fs.writeFileSync(
    out,
    scored.map((r) => JSON.stringify({ id: r.id, label: r.label, score: r.score, reasons: r.reasons.map((x) => x.id), file: r.file })).join('\n') + '\n',
  );
  console.log(`\n글별 점수: ${path.relative(process.cwd(), out)}`);
}

main();
