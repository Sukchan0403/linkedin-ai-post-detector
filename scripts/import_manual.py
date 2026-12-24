#!/usr/bin/env python3
"""
collect.html 에서 내보낸 파일(manual_ai_*.jsonl)을 학습 데이터로 바꾼다.

    python3 scripts/import_manual.py ~/Downloads/manual_ai_2026-12-24.jsonl
    # → data/raw/train_ai_manual.jsonl (같은 번호는 새 파일 내용으로 덮어씀)

- 남아 있는 챗봇 머리말·꼬리말과 굵게 표시를 지운다 (collect_public.strip_chat 과 같은 규칙)
- 맨 위 제목 줄을 지운다: 웹에서 만든 글은 95%가 제목으로 시작하지만 학습용 사람 글은 12% 라서,
  남겨 두면 모델이 "제목으로 시작하면 AI" 를 배운다
- 너무 짧거나, 한국어가 아니거나, 빈칸 양식([이름] 등)이 남은 글은 이유와 함께 건너뛴다
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collect_public import hangul_ratio, strip_chat  # noqa: E402

OUT = ROOT / "data" / "raw" / "train_ai_manual.jsonl"
MIN_CHARS = 150
# 채워 넣지 않은 빈칸만 잡는다. [백준], [TIL] 같은 말머리나 dp[i + 1] 같은 코드는 빈칸이 아니다.
PLACEHOLDER = re.compile(
    r"\[[^\]\n]{0,20}(이름|성함|회사|기업|날짜|링크|본인|직무|직함|학교|팀명|프로젝트명|URL|Name|Company|Date|Link)[^\]\n]{0,20}\]"
    r"|\b(OO|○○|XX|ㅇㅇ)(?=[가-힣\s]|$)",
    re.I,
)
SENTENCE_END = re.compile(r"[.!?…~]$|[다요죠까네]$")


def drop_title(text):
    """첫 문단이 문장으로 끝나지 않는 짧은 한 줄(제목)이면 지운다."""
    paras = re.split(r"\n\s*\n", text.strip(), maxsplit=1)
    first = paras[0].strip()
    if len(paras) == 2 and "\n" not in first and len(first) < 80 and not SENTENCE_END.search(first):
        return paras[1].strip()
    return text.strip()


def main():
    if len(sys.argv) < 2:
        sys.exit("사용법: python3 scripts/import_manual.py <내보낸 파일.jsonl>...")

    rows = {}
    if OUT.exists():
        for line in OUT.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                rows[(r["family"], r["n"])] = r

    added, skipped = 0, []
    for path in sys.argv[1:]:
        for line in Path(path).expanduser().read_text().splitlines():
            if not line.strip():
                continue
            src = json.loads(line)
            text = drop_title(strip_chat(src["text"].replace("\r", "")))
            reason = None
            if len(text) < MIN_CHARS:
                reason = f"너무 짧음 ({len(text)}자)"
            elif hangul_ratio(text) < 0.6:
                reason = "한국어 비율이 낮음"
            elif PLACEHOLDER.search(text):
                reason = "빈칸 양식이 남아 있음 ([이름], OO 등)"
            if reason:
                skipped.append((src["n"], src["family"], reason))
                continue
            rows[(src["family"], src["n"])] = {
                "id": f"manual-{src['family']}-{src['n']:03d}",
                "label": "ai",
                "source": "manual-web",
                "generator": src.get("model_name") or src["family"],
                "family": src["family"],
                "style": src["style"],
                "topic_of": src["topic_of"],
                "title": src["title"],
                "n": src["n"],
                "text": text,
            }
            added += 1

    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(rows.values(), key=lambda r: r["n"])))
    by = {}
    for r in rows.values():
        by[r["family"]] = by.get(r["family"], 0) + 1
    print(f"가져옴 {added}개 · 건너뜀 {len(skipped)}개 → {OUT.relative_to(ROOT)} (전체 {len(rows)}개: {by})")
    for n, fam, reason in skipped:
        print(f"  #{n} {fam}: {reason}")


if __name__ == "__main__":
    main()
