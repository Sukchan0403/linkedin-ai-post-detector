#!/usr/bin/env python3
"""
collect.html 에서 내보낸 파일(manual_ai_*.jsonl)을 학습 데이터로 바꾼다.

    python3 scripts/import_manual.py ~/Downloads/manual_ai_2026-12-24.jsonl
    # → data/raw/train_ai_manual.jsonl (같은 번호는 새 파일 내용으로 덮어씀)

- 남아 있는 챗봇 머리말·꼬리말과 굵게 표시를 지운다 (collect_public.strip_chat 과 같은 규칙)
- 너무 짧거나, 한국어가 아니거나, 빈칸 양식([이름] 등)이 남은 글은 이유와 함께 건너뛴다
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collect_public import PLACEHOLDER, hangul_ratio, strip_chat  # noqa: E402

OUT = ROOT / "data" / "raw" / "train_ai_manual.jsonl"
MIN_CHARS = 150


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
            text = strip_chat(src["text"].replace("\r", "")).strip()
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
