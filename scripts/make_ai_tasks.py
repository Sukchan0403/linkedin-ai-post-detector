#!/usr/bin/env python3
"""
사람 글의 주제로 AI 글 작성 작업(batch)을 만든다. 에이전트나 API 생성기가 이 파일을 읽어 글을 쓴다.

    python3 scripts/make_ai_tasks.py data/raw/train_human.jsonl data/tasks/train --start 0 --count 600 --batch 100 --first-batch 1

- 사람 글 하나당 AI 글 하나 (같은 주제)
- 문체는 TRAIN_STYLES 를 돌아가며, 모델은 opus / sonnet / haiku 를 batch 마다 돌아가며 배정
"""
import argparse
import json
import sys
import types
from pathlib import Path

sys.modules.setdefault("anthropic", types.ModuleType("anthropic"))  # 프롬프트 함수만 쓰므로 SDK 불필요
sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_ai as g  # noqa: E402

MODELS = ["opus", "sonnet", "haiku"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("human", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, required=True)
    ap.add_argument("--batch", type=int, default=100)
    ap.add_argument("--first-batch", type=int, default=1)
    args = ap.parse_args()

    rows = [json.loads(l) for l in args.human.read_text().splitlines() if l.strip()]
    rows = rows[args.start : args.start + args.count]
    if len(rows) < args.count:
        sys.exit(f"사람 글이 부족합니다: {len(rows)}/{args.count}")

    styles = list(g.TRAIN_STYLES)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for k in range(0, len(rows), args.batch):
        n = args.first_batch + k // args.batch
        tasks = []
        for j, r in enumerate(rows[k : k + args.batch]):
            style = styles[(args.start + k + j) % len(styles)]
            tasks.append({"topic_of": r["id"], "title": r["title"], "style": style, "prompt": g.build_prompt(r, style)})
        path = args.out_dir / f"batch_{n}.json"
        path.write_text(json.dumps({"model": MODELS[(n - 1) % len(MODELS)], "tasks": tasks}, ensure_ascii=False, indent=1))
        print(path, len(tasks), MODELS[(n - 1) % len(MODELS)])


if __name__ == "__main__":
    main()
