#!/usr/bin/env python3
"""
사람 글과 같은 주제로 AI 글을 생성해 평가 데이터의 AI 쪽을 만든다.

사람 글(velog_human.jsonl)마다 제목·키워드·태그를 주제로 주고, 문체를 돌려가며 생성한다.
주제를 맞춰야 판별기가 "주제"가 아니라 "문체"를 보고 구분하는지 평가할 수 있다.

준비:
    pip install anthropic
    ant auth login   # 또는 ANTHROPIC_API_KEY 설정

사용법:
    python3 scripts/generate_ai.py --limit 200
    python3 scripts/generate_ai.py --limit 200 --model claude-haiku-5-5   # 다른 모델로 한 세트 더
"""
import argparse
import json
import sys
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
HUMAN = ROOT / "data" / "raw" / "velog_human.jsonl"

# 사람이 실제로 쓰는 방식을 흉내 낸 요청들. 일부러 "AI 티 안 나게"도 섞는다.
STYLES = {
    "linkedin": "링크드인에 올릴 글로 써줘. 존댓말.",
    "blog": "개발 블로그(벨로그)에 올릴 회고 글의 도입부로 써줘. 존댓말.",
    "banmal": "친구한테 얘기하듯 반말로 편하게 써줘. SNS에 올릴 글이야.",
    "humanized": "AI가 쓴 티가 안 나게, 실제 사람이 쓴 것처럼 자연스럽게 써줘. 말투는 네가 판단해서 골라.",
}

# 학습 데이터에만 추가로 쓰는 문체 (평가 세트는 위 4개로 만들었다)
TRAIN_STYLES = {
    **STYLES,
    "short_sns": "SNS에 올릴 짧은 글로 300~500자 정도로 써줘. 말투는 자유.",
    "advice": "같은 길을 준비하는 후배에게 조언하는 글로 써줘. 존댓말.",
}

SYSTEM = "사용자가 요청한 글 본문만 출력한다. 제목, 머리말, 설명, 따옴표 없이 본문만."


def build_prompt(row, style):
    tags = ", ".join(row.get("tags") or [])
    return (
        f"주제: {row['title']}\n"
        f"관련 키워드: {row['keyword']}{', ' + tags if tags else ''}\n\n"
        f"이 주제로 개발자 본인의 경험을 담은 글을 한국어로 400~1200자 정도 써줘. {TRAIN_STYLES[style]}"
    )


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--limit", type=int, default=200, help="생성할 글 수")
    ap.add_argument("--effort", default="low", help="글쓰기는 깊은 추론이 필요 없어 low 로 충분")
    args = ap.parse_args()

    humans = load_jsonl(HUMAN)
    if not humans:
        sys.exit(f"사람 글이 없습니다: {HUMAN} (먼저 collect_velog.py 실행)")

    out_path = ROOT / "data" / "raw" / f"ai_{args.model}.jsonl"
    done = {r["topic_of"] for r in load_jsonl(out_path)}
    style_names = list(STYLES)
    client = anthropic.Anthropic()

    made = len(done)
    with out_path.open("a") as f:
        for i, row in enumerate(humans):
            if made >= args.limit:
                break
            if row["id"] in done:
                continue
            style = style_names[i % len(style_names)]
            try:
                response = client.beta.messages.create(
                    model=args.model,
                    max_tokens=8000,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    output_config={"effort": args.effort},
                    system=SYSTEM,
                    messages=[{"role": "user", "content": build_prompt(row, style)}],
                )
            except anthropic.RateLimitError:
                sys.exit("요청 한도 초과. 잠시 뒤 다시 실행하면 이어서 생성합니다.")
            except anthropic.APIStatusError as e:
                print(f"  실패 {row['id']}: {e.status_code} {e.message}", file=sys.stderr)
                continue

            if response.stop_reason == "refusal":
                print(f"  거절됨 {row['id']}", file=sys.stderr)
                continue
            text = "".join(b.text for b in response.content if b.type == "text").strip()
            if len(text) < 200:
                continue

            f.write(json.dumps({
                "id": f"ai-{args.model}-{row['id']}",
                "label": "ai",
                "source": "generated",
                "generator": response.model,
                "style": style,
                "topic_of": row["id"],
                "title": row["title"],
                "text": text,
            }, ensure_ascii=False) + "\n")
            f.flush()
            made += 1
            print(f"[{made:3d}] {style:9s} {row['title'][:40]}")

    print(f"완료: {made}개 → {out_path}")


if __name__ == "__main__":
    main()
