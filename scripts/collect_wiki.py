#!/usr/bin/env python3
"""
한국어 위키백과에서 "설명하는 사람 글"을 모은다 → data/raw/wiki_ko.jsonl (gitignore)

    python3 scripts/collect_wiki.py

왜: ChatGPT·Gemini 일반 답변(설명문)을 학습에 넣으면 모델이 "설명하는 글 = AI" 를 배워
사람이 쓴 설명문까지 AI 로 찍는다. 같은 종류의 사람 글을 함께 넣어 그 지름길을 막는다.

- 출처: HF wikimedia/wikipedia 20231101.ko (CC BY-SA 3.0 / GFDL). 원문은 배포하지 않는다
- 문서마다 산문 문단을 이어 붙여 150~700자 한 덩어리만 쓴다 (제목·목록·표는 버림)
"""
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "wiki_ko.jsonl"
MORE = ROOT / "data" / "raw" / "wiki_ko_more.jsonl"  # 학습에만 쓰는 추가분. wiki_ko 의 시험용 20% 가 바뀌지 않게 따로 둔다
API = "https://datasets-server.huggingface.co/rows?"
UA = "ai-text-eval-dataset-bot/0.1 (non-commercial research; low rate)"
TOTAL = 647897
PAGES = 30  # 100개씩, 문서 번호 전체에 고르게
MIN_CHARS, MAX_CHARS = 150, 700
SENTENCE_END = re.compile(r"[.?!]$|[다요]$")


def get(offset):
    q = dict(dataset="wikimedia/wikipedia", config="20231101.ko", split="train", offset=offset, length=100)
    req = urllib.request.Request(API + urllib.parse.urlencode(q), headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())["rows"]
        except OSError:
            time.sleep(5 * (attempt + 1))
    return []


def prose(text):
    """산문 문단만 이어 붙여 MAX_CHARS 이하 한 덩어리. 괄호 안이 빈 흔적 "(, )" 은 지운다."""
    text = re.sub(r"\(\s*[,;]?\s*\)", "", text)
    text = re.sub(r"\(\s*[,;]\s*", "(", text)  # "(, 1960년" → "(1960년" (발음 기호가 빠진 자리)
    text = re.sub(r",\s*,", ",", text)
    out = ""
    for para in re.split(r"\n+", text):
        para = re.sub(r"\s+", " ", para).strip()
        if len(para) < 60 or not SENTENCE_END.search(para) or len(re.findall("[가-힣]", para)) / len(para) < 0.5:
            if out:
                break  # 산문이 끊기면 거기까지
            continue
        if len(out) + len(para) > MAX_CHARS:
            break
        out = (out + "\n\n" + para).strip()
    return out if len(out) >= MIN_CHARS else None


def collect(out, offsets, seen):
    rows = []
    with ThreadPoolExecutor(3) as pool:
        pages = list(pool.map(get, offsets))
    if not all(pages):
        raise SystemExit(f"받지 못한 페이지가 {sum(not p for p in pages)}개 있어 저장하지 않았습니다. 다시 실행하세요")
    for page in pages:
        for x in page:
            r = x["row"]
            text = prose(r["text"])
            if text and r["id"] not in seen:
                seen.add(r["id"])
                rows.append({"id": f"wiki-{r['id']}", "label": "human", "source": "ko.wikipedia", "title": r["title"], "text": text})
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {len(rows)}개")


def main():
    step, seen = TOTAL // PAGES, set()
    collect(OUT, [i * step for i in range(PAGES)], seen)
    collect(MORE, [i * step + step * k // 3 for k in (1, 2) for i in range(PAGES)], seen)


if __name__ == "__main__":
    main()
