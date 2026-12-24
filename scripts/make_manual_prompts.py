#!/usr/bin/env python3
"""
ChatGPT·Gemini 웹에서 직접 AI 글을 만들기 위한 작업 페이지를 만든다.

    python3 scripts/make_manual_prompts.py            # → data/manual/collect.html
    open data/manual/collect.html

- 주제는 학습용 사람 글(train_human.jsonl)에서 고른다. 평가·외부 시험 주제는 쓰지 않는다.
- ChatGPT / Gemini 를 번갈아 배정하고, 문체(TRAIN_STYLES)가 고르게 섞이도록 순서를 잡는다.
  앞에서부터 원하는 만큼만 해도 된다.
- 페이지에서 답변을 붙여넣으면 브라우저에 자동 저장되고, "내보내기"로 JSONL 파일을 받는다.
  받은 파일은 scripts/import_manual.py 로 학습 데이터로 바꾼다.
"""
import argparse
import json
import sys
import types
from pathlib import Path

sys.modules.setdefault("anthropic", types.ModuleType("anthropic"))  # 프롬프트 함수만 쓰므로 SDK 불필요
sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_ai as g  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FAMILIES = ["chatgpt", "gemini"]

PAGE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ChatGPT·Gemini 글 수집</title>
<style>
  body { max-width: 860px; margin: 32px auto; padding: 0 20px; font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", sans-serif; color: #1d2226; background: #f4f2ee; }
  h1 { margin: 0 0 6px; font-size: 22px; }
  .guide { padding: 12px 16px; border-radius: 10px; background: #fff; border: 1px solid #e0dfdc; }
  .guide li { margin: 2px 0; }
  .bar { position: sticky; top: 0; z-index: 1; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 16px 0; padding: 10px 14px; border-radius: 10px; background: #1d2226; color: #fff; }
  .bar label { display: flex; gap: 6px; align-items: center; }
  .bar input[type=text] { width: 150px; padding: 3px 6px; border-radius: 6px; border: 0; }
  .bar button { padding: 5px 12px; border: 0; border-radius: 6px; background: #fff; font: inherit; cursor: pointer; }
  .bar .count { margin-left: auto; font-variant-numeric: tabular-nums; }
  .item { margin: 10px 0; padding: 12px 14px; border-radius: 10px; background: #fff; border: 1px solid #e0dfdc; }
  .item.done { border-color: #17b26a; }
  .item.hidden { display: none; }
  .head { display: flex; gap: 8px; align-items: center; font-size: 13px; color: #5f6b7a; }
  .tag { padding: 1px 8px; border-radius: 999px; font-weight: 600; }
  .tag.chatgpt { background: #e9f7ef; color: #067647; }
  .tag.gemini { background: #e8f0fe; color: #1a56db; }
  .head button { margin-left: auto; padding: 3px 10px; border: 1px solid #c9d0d8; border-radius: 6px; background: #fff; font: inherit; cursor: pointer; }
  pre { margin: 8px 0; padding: 10px; border-radius: 8px; background: #f6f7f9; white-space: pre-wrap; font: inherit; }
  textarea { width: 100%; min-height: 70px; box-sizing: border-box; padding: 8px; border: 1px solid #c9d0d8; border-radius: 8px; font: inherit; resize: vertical; }
  .warn { color: #b42318; font-size: 13px; }
</style>
</head>
<body>
<h1>ChatGPT·Gemini 글 수집</h1>
<div class="guide">
  <ol>
    <li><b>복사</b>를 눌러 프롬프트를 복사하고, 표시된 서비스(ChatGPT 또는 Gemini)에 붙여넣습니다.</li>
    <li><b>프롬프트마다 새 채팅</b>에서 하세요. ChatGPT는 "임시 채팅", Gemini는 "새 채팅"을 쓰면 앞 대화의 영향을 받지 않습니다.</li>
    <li>답변에서 <b>글 본문만</b> 복사해 아래 칸에 붙여넣습니다. "물론이죠! 다음은…" 같은 머리말과 끝의 설명은 빼 주세요.</li>
    <li>위쪽 칸에 쓴 <b>모델 이름</b>(예: GPT-5, Gemini 2.5 Flash)이 함께 저장됩니다. 화면에 표시된 이름을 그대로 적으면 됩니다.</li>
    <li>입력한 내용은 이 브라우저에 자동 저장됩니다. 끝나면 <b>내보내기</b>를 눌러 파일을 받으세요.</li>
  </ol>
</div>
<div class="bar">
  <label>ChatGPT 모델 <input type="text" id="model-chatgpt" placeholder="예: GPT-5"></label>
  <label>Gemini 모델 <input type="text" id="model-gemini" placeholder="예: Gemini 2.5 Flash"></label>
  <label><input type="checkbox" id="hide-done"> 완료 숨기기</label>
  <button id="export">내보내기</button>
  <span class="count" id="count"></span>
</div>
<div id="list"></div>
<script>
const PROMPTS = __PROMPTS__;
const KEY = 'manual-ai-posts-v1';
const state = JSON.parse(localStorage.getItem(KEY) || '{"answers":{},"models":{}}');
const save = () => localStorage.setItem(KEY, JSON.stringify(state));
const $ = (id) => document.getElementById(id);

for (const f of ['chatgpt', 'gemini']) {
  const input = $('model-' + f);
  input.value = state.models[f] || '';
  input.addEventListener('input', () => { state.models[f] = input.value.trim(); save(); });
}

function count() {
  const done = PROMPTS.filter((p) => (state.answers[p.n] || '').trim().length >= 150);
  const by = (f) => done.filter((p) => p.family === f).length;
  $('count').textContent = `완료 ${done.length}/${PROMPTS.length} · ChatGPT ${by('chatgpt')} · Gemini ${by('gemini')}`;
}

const list = $('list');
for (const p of PROMPTS) {
  const item = document.createElement('div');
  item.className = 'item';
  const head = document.createElement('div');
  head.className = 'head';
  const num = document.createElement('b'); num.textContent = '#' + p.n;
  const tag = document.createElement('span'); tag.className = 'tag ' + p.family; tag.textContent = p.family === 'chatgpt' ? 'ChatGPT' : 'Gemini';
  const style = document.createElement('span'); style.textContent = p.style;
  const copy = document.createElement('button'); copy.textContent = '복사';
  copy.addEventListener('click', async () => { await navigator.clipboard.writeText(p.prompt); copy.textContent = '복사됨'; setTimeout(() => (copy.textContent = '복사'), 1200); });
  head.append(num, tag, style, copy);
  const pre = document.createElement('pre'); pre.textContent = p.prompt;
  const ta = document.createElement('textarea'); ta.placeholder = '답변의 글 본문만 붙여넣기'; ta.value = state.answers[p.n] || '';
  const warn = document.createElement('div'); warn.className = 'warn';
  const refresh = () => {
    const t = ta.value.trim();
    item.classList.toggle('done', t.length >= 150);
    warn.textContent = t && t.length < 150 ? '너무 짧습니다 (150자 이상)' : /^(물론|네[,.!]|좋아요|다음은|아래는|Sure|Here)/.test(t) ? '머리말이 들어간 것 같습니다. 본문만 남겨주세요.' : '';
    item.classList.toggle('hidden', $('hide-done').checked && t.length >= 150);
  };
  ta.addEventListener('input', () => { state.answers[p.n] = ta.value; save(); refresh(); count(); });
  item._refresh = refresh;
  item.append(head, pre, ta, warn);
  list.append(item);
  refresh();
}
$('hide-done').addEventListener('change', () => list.childNodes.forEach((i) => i._refresh()));
count();

$('export').addEventListener('click', () => {
  const rows = PROMPTS.filter((p) => (state.answers[p.n] || '').trim().length >= 150).map((p) => JSON.stringify({
    n: p.n, topic_of: p.topic_of, title: p.title, style: p.style, family: p.family,
    model_name: state.models[p.family] || '', prompt: p.prompt, text: state.answers[p.n].trim(),
  }));
  if (!rows.length) return alert('아직 완료한 글이 없습니다.');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join('\n') + '\n'], { type: 'application/json' }));
  a.download = `manual_ai_${new Date().toISOString().slice(0, 10)}.jsonl`;
  a.click();
});
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=160)
    ap.add_argument("--human", type=Path, default=ROOT / "data" / "raw" / "train_human.jsonl")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "manual" / "collect.html")
    args = ap.parse_args()

    rows = [json.loads(l) for l in args.human.read_text().splitlines() if l.strip()]
    # 학습용 주제만 쓴다는 것을 확인 (평가 세트 작성자와 겹치면 안 됨)
    eval_authors = {json.loads(l)["author"] for l in (ROOT / "data" / "raw" / "velog_human.jsonl").read_text().splitlines() if l.strip()}
    assert not eval_authors & {r["author"] for r in rows}, "평가 세트 작성자의 글이 섞여 있습니다"

    styles = list(g.TRAIN_STYLES)
    prompts = []
    # 학습 주제를 뒤에서부터 쓴다: 앞쪽 주제는 Claude 글 생성에 먼저 쓰였으니 섞어 쓰기 위함 (주제 겹침 자체는 문제없음)
    for i, r in enumerate(rows[::-1][: args.count]):
        family = FAMILIES[i % 2]
        style = styles[(i // 2) % len(styles)]  # ChatGPT·Gemini 가 같은 문체를 번갈아 받도록
        prompts.append({"n": i + 1, "topic_of": r["id"], "title": r["title"], "family": family,
                        "style": style, "prompt": g.build_prompt(r, style)})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(PAGE.replace("__PROMPTS__", json.dumps(prompts, ensure_ascii=False)))
    print(f"{args.out.relative_to(ROOT)}: 프롬프트 {len(prompts)}개 "
          f"(ChatGPT {sum(p['family'] == 'chatgpt' for p in prompts)}, Gemini {sum(p['family'] == 'gemini' for p in prompts)})")


if __name__ == "__main__":
    main()
