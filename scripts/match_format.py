#!/usr/bin/env python3
"""
사람 글과 AI 글의 길이·줄바꿈 형식을 맞춘다 (평가·학습이 "문체"만 보게 하려고).

- 문단 안의 줄바꿈(벨로그 Markdown 의 한 줄 띄움)은 공백으로 합치고, 문단은 빈 줄 하나로 구분
- 사람 글은 짝이 되는 AI 글 길이(±15%)에 맞춰 문장 끝에서 자른다

    python3 scripts/match_format.py data/raw/eval_human_200.jsonl data/raw/eval_ai_200.jsonl data/eval/
"""
import json
import random
import re
import sys
from pathlib import Path


def normalize(text):
    paras = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    return "\n\n".join(p for p in paras if p)


def cut(text, target):
    """target 길이 근처의 마지막 문장 끝에서 자른다."""
    if len(text) <= target:
        return text
    head = text[: int(target * 1.15)]
    ends = [m.end() for m in re.finditer(r"[.!?。…~]+[\"')\]]?(?=\s|$)|다(?=\s|$)|요(?=\s|$)", head)]
    ends = [e for e in ends if e >= target * 0.85] or ends
    return head[: ends[-1]].strip() if ends else head.strip()


def main():
    human_path, ai_path, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)
    humans = [json.loads(l) for l in open(human_path)]
    ais = [json.loads(l) for l in open(ai_path)]
    ai_by_topic = {a["topic_of"]: a for a in ais}
    lengths = [len(normalize(a["text"])) for a in ais]
    rng = random.Random(0)

    with open(out_dir / "human.jsonl", "w") as f:
        for h in humans:
            pair = ai_by_topic.get(h["id"])
            target = len(normalize(pair["text"])) if pair else rng.choice(lengths)
            f.write(json.dumps({**h, "text": cut(normalize(h["text"]), target)}, ensure_ascii=False) + "\n")
    with open(out_dir / "ai.jsonl", "w") as f:
        for a in ais:
            f.write(json.dumps({**a, "text": normalize(a["text"])}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
