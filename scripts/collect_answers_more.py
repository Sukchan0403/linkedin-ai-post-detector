#!/usr/bin/env python3
"""
학습용 ChatGPT·Gemini 한국어 답변을 더 모은다 → data/raw/answers_more.jsonl (gitignore)

    python3 scripts/collect_answers_more.py    # collect_public.py 와 prepare_public.py 를 먼저 실행

collect_public.py 는 대화의 첫 답변 중 목록 없는 글만 남긴다. 여기서는 같은 공개 대화에서 뒤이은 답변과
목록이 조금 섞인 답변까지 모은다.

- 시험용 글(ko_answers 시험 절반, ko_posts)과 요청이 하나라도 같은 대화는 통째로 뺀다
- 앞선 요청의 글을 20% 넘게 그대로 옮긴 답변은 뺀다 (사람이 쓴 글을 AI 글로 배우지 않게)
"""
import hashlib
import json
import re
from collections import Counter

import collect_public as P
from prepare_public import BAD_ANSWER
from train_wide import ROOT, answer_in_train, prompt_group, read

OUT = ROOT / "data" / "raw" / "answers_more.jsonl"
SOURCES = [(P.A100, "\"language\"='Korean'"), (P.A140, "\"language\"='ko'"), (P.WILD, "\"language\"='Korean'")]


def key(text):
    return "".join(text.split())[:120]


def copied(prompt, text, n=12):
    """답변의 12글자 조각 중 요청에도 있는 비율"""
    p, t = "".join(prompt.split()), "".join(text.split())
    grams = {p[i : i + n] for i in range(len(p) - n + 1)}
    total = max(1, len(t) - n + 1)
    return sum(t[i : i + n] in grams for i in range(total)) / total


def conversations(row):
    if "conversation" in row:
        return [(row["model"], row["conversation"])]
    return [(row["model_a"], row["conversation_a"]), (row["model_b"], row["conversation_b"])]


def main():
    answers = read(ROOT / "data" / "external" / "ko_answers.jsonl")
    test = [r for r in answers if not answer_in_train(r)] + read(ROOT / "data" / "external" / "ko_posts.jsonl")
    test_prompts = {key(r["prompt"]) for r in test}
    seen = {key(r["text"]) for r in test + answers}
    rows = []
    for dataset, where in SOURCES:
        for row in P.pages("filter", dataset, None, where=where):
            for model, conv in conversations(row):
                conv = json.loads(conv) if isinstance(conv, str) else conv
                prompts = [P.message_text(m) for m in conv[::2]]
                if not P.family(model) or any(key(p[:1000]) in test_prompts for p in prompts):
                    continue
                for i, msg in enumerate(conv[1::2]):
                    text = P.prose(P.message_text(msg))
                    if not text or P.hangul_ratio(text) <= 0.6 or BAD_ANSWER.search(text) or key(text) in seen:
                        continue
                    if max(copied(p, text) for p in prompts[: i + 1]) > 0.2:
                        continue
                    seen.add(key(text))
                    rows.append({"id": "ans-" + hashlib.sha1(text.encode()).hexdigest()[:16], "label": "ai", "source": dataset,
                                 "generator": model, "family": P.family(model), "group": prompt_group(prompts[0][:1000]),
                                 "user": row.get("hashed_ip"), "text": text})
    # 해시 순서로 저장해, 대화마다 앞에서 몇 개만 써도 고르게 뽑힌다
    rows.sort(key=lambda r: hashlib.sha256(r["id"].encode()).hexdigest())
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(rows)}개 (대화 {len({r['group'] for r in rows})}개)", dict(Counter(r["family"] for r in rows)))


if __name__ == "__main__":
    main()
