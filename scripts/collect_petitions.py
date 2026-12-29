#!/usr/bin/env python3
"""
"확실한 사람 글"로 청와대 국민청원 글을 모은다 (data/ 는 gitignore)

    python3 scripts/collect_petitions.py
    → data/external/petitions_ko.jsonl   오탐 시험용
    → data/raw/petitions_ko.jsonl        학습용 (시험용과 다른 위치에서 뽑고, 겹치는 글은 뺀다)

왜: ChatGPT 공개(2022-11-30) 전에 쓴 글이라 사람이 쓴 것이 확실하고, 개인이 자기 사정을 설명하는 글이라
위키백과보다 게시글에 가깝다. 링크드인 옛날 글을 손으로 모으지 않아도 모델을 바꿀 때마다 오탐을 잴 수 있다.

- 시험용 글은 학습에 넣지 않는다. 다만 같은 게시판 글을 학습에 쓰므로 이 시험만으로는 후하게 나온다.
  다른 종류의 격식체 글(collect_formal.py)도 함께 본다
- 링크드인 글은 아니므로, 링크드인에서의 오탐률은 이 값과 다를 수 있다
- 출처: HF heegyu/korean-petitions (데이터셋 표시는 MIT). 원문은 배포하지 않는다
"""
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST = ROOT / "data" / "external" / "petitions_ko.jsonl"
TRAIN = ROOT / "data" / "raw" / "petitions_ko.jsonl"
API = "https://datasets-server.huggingface.co/rows?dataset=heegyu%2Fkorean-petitions&config=default&split=train&offset={}&length=100"
UA = "ai-text-eval-dataset-bot/0.1 (non-commercial research; low rate)"
TOTAL = 436660
PAGES = 36  # 100개씩, 전체 기간에 고르게
MIN_CHARS, MAX_CHARS = 150, 5000
BEFORE = "2022-11"


def get(offset):
    req = urllib.request.Request(API.format(offset), headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())["rows"]
        except OSError as e:
            err = e
    raise SystemExit(f"{offset} 위치를 받지 못했습니다: {err}")  # 표본이 조용히 줄지 않게 멈춘다


def collect(out, shift, seen):
    step = TOTAL // PAGES
    with ThreadPoolExecutor(4) as pool:
        pages = list(pool.map(get, [i * step + shift for i in range(PAGES)]))
    rows = []
    for x in (x for page in pages for x in page):
        r = x["row"]
        text = (r["content"] or "").strip()
        key = "".join(text.split())[:100]  # 같은 청원을 복사해 올린 글은 하나만 센다
        if r["begin"] >= BEFORE or not MIN_CHARS <= len(text) <= MAX_CHARS or key in seen:
            continue
        seen.add(key)
        rows.append({"id": f"petition-{r['petition_idx']}", "label": "human", "source": "korean-petitions",
                     "date": r["begin"][:10], "text": text})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {len(rows)}개 ({min(r['date'] for r in rows)} ~ {max(r['date'] for r in rows)})")


def main():
    seen = set()  # 시험용을 먼저 모아, 같은 글이 학습용에 들어가지 않게 한다
    collect(TEST, 0, seen)
    collect(TRAIN, TOTAL // PAGES // 2, seen)


if __name__ == "__main__":
    main()
