#!/usr/bin/env python3
"""
사람이 쓴 격식체 글(연설문·담화문·기념사, 옛 소설과 동화의 "~습니다" 문단)을 위키문헌에서 모은다.

    .venv/bin/pip install pyarrow
    .venv/bin/python scripts/collect_formal.py    # 약 300MB 를 받아 필요한 문단만 남긴다

    → data/raw/formal_ko.jsonl        학습용 (문서 절반)
    → data/external/formal_ko.jsonl   시험용 (나머지 절반)

왜: 모델이 격식 있게 의견을 말하는 사람 글을 AI 로 의심했다. 이 시험 글에서 오탐이 18% 였다 (2026-12-29).

- 문서 제목으로 나눠, 같은 글의 문단이 학습과 시험에 함께 들어가지 않는다
- 제목이나 앞부분에 2022년 이후 연도가 보이는 글은 뺀다. 연도가 안 적힌 글도 데이터가 2023년 12월 사본이고
  대부분 저작권이 끝난 옛 글이라 사람이 쓴 것으로 본다
- 출처: HF wikimedia/wikisource 20231201.ko. 원문은 배포하지 않는다
"""
import hashlib
import json
import re
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAIN = ROOT / "data" / "raw" / "formal_ko.jsonl"
TEST = ROOT / "data" / "external" / "formal_ko.jsonl"
URL = "https://huggingface.co/datasets/wikimedia/wikisource/resolve/main/20231201.ko/train-0000{}-of-00002.parquet"
SKIP_TITLE = re.compile("판결|결정|헌법|법률|조약|성경|복음|창세기")  # 법조문·성경은 게시글과 너무 다르다
PER_DOC = 3  # 긴 문서 하나가 결과를 좌우하지 않게


def in_test(title):
    return int(hashlib.sha256(title.encode()).hexdigest()[:8], 16) % 2 == 0


def passages(text):
    """문단을 이어 붙여 400자 넘는 덩어리로. 문장 절반 이상이 "~니다" 로 끝나는 것만."""
    out, cur = [], ""
    for para in re.split(r"\n+", text):
        para = re.sub(r"\s+", " ", para).strip()
        if len(para) < 20 or len(re.findall("[가-힣]", para)) < 0.6 * len(para) or re.search("[一-龥ㆍᆞ]", para):
            continue
        cur = (cur + "\n\n" + para).strip()
        if len(cur) < 400:
            continue
        ends, formal = len(re.findall(r"[가-힣][.!?]", cur)), len(re.findall(r"니다[.!?]", cur))
        if formal >= 3 and formal >= 0.5 * ends and len(cur) < 2500:
            out.append(cur)
        cur = ""
        if len(out) >= PER_DOC:
            break
    return out


def main():
    import pyarrow.parquet as pq  # noqa: PLC0415

    rows = {True: [], False: []}
    with tempfile.TemporaryDirectory() as tmp:
        for i in (0, 1):
            path = Path(tmp) / f"{i}.parquet"
            urllib.request.urlretrieve(URL.format(i), path)
            for batch in pq.ParquetFile(path).iter_batches(500, columns=["title", "text"]):
                for title, text in zip(batch["title"].to_pylist(), batch["text"].to_pylist()):
                    years = re.findall(r"20\d\d", title + text[:300])
                    if SKIP_TITLE.search(title) or any(int(y) >= 2022 for y in years):
                        continue
                    for n, p in enumerate(passages(text)):
                        rows[in_test(title)].append({"id": f"formal-{title}-{n}", "label": "human", "source": "ko.wikisource",
                                                     "title": title, "text": p})
    for out, part in ((TRAIN, rows[False]), (TEST, rows[True])):
        # 해시 순서로 저장해, 앞에서부터 몇 개만 써도 고르게 섞인다
        part.sort(key=lambda r: hashlib.sha256(r["id"].encode()).hexdigest())
        out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part), encoding="utf-8")
        print(f"{out.relative_to(ROOT)}: {len(part)}개 (문서 {len({r['title'] for r in part})}개)")


if __name__ == "__main__":
    main()
