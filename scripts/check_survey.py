#!/usr/bin/env python3
"""
설문(구글 폼 CSV)으로 받은 글로 오탐률과 탐지율을 잰다. 확장과 같은 판단(src/judge.js)을 그대로 쓴다.

    python3 scripts/check_survey.py 응답.csv
    python3 scripts/check_survey.py 응답.csv --human "직접 쓴 글" --ai "AI 글"   # 열을 잘못 찾을 때

- 동의하지 않은 응답은 쓰지 않는다. 동의 열이 없으면 멈춘다 (--no-consent-column 으로 넘어갈 수 있음)
- 이메일·전화번호·링크는 지우고, 이름·이메일 같은 다른 열은 읽지 않는다
- 정리한 글은 data/external/survey.jsonl 에 저장한다 (Git 에 안 올라감). 시험용이므로 학습에 넣지 않는다
"""
import argparse
import csv
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_FPR, MIN_RECALL = 0.02, 0.50  # V1 목표
MIN_ROWS = 30  # 이보다 적으면 통과·미달을 말하지 않는다

# 위에서부터 먼저 맞는 종류로 정한다. ("AI 없이 직접 쓴 글" 이 AI 글로 분류되지 않게)
COLUMNS = [
    ("consent", r"동의"),
    ("period", r"시기|언제"),
    ("tool", r"프롬프트|사용한 ?AI|어떤 ?AI"),
    ("human", r"직접 ?(쓴|쓰|작성)|AI ?없이"),
    ("ai", r"ChatGPT|Gemini|챗지피티|제미나이|시켜|AI ?(가|로|글)"),
]

NODE = """
const fs = require('fs');
const { judge } = require(process.cwd() + '/src/judge.js');
const data = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const model = require(process.cwd() + '/src/model.js').create(data);
const texts = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map((t) => {
  const r = judge(t, model, data.threshold ?? 0.5);
  return { label: r.label, engine: r.engine, score: r.modelScore };
})));
"""


def read_csv(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return list(csv.reader(io.StringIO(raw.decode(enc), newline="")))
        except UnicodeDecodeError:
            continue
    sys.exit("CSV 글자를 읽지 못했습니다. UTF-8 CSV 로 다시 저장해 주세요.")


def find_columns(header, args):
    found = {k: [] for k, _ in COLUMNS}
    for i, name in enumerate(header):
        for kind, pattern in COLUMNS:
            if re.search(pattern, name, re.I):
                found[kind].append(i)
                break
    for kind in ("human", "ai"):
        wanted = getattr(args, kind)
        if wanted:
            found[kind] = [i for i, name in enumerate(header) if wanted in name]
    return found


def scrub(text):
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[이메일]", text)
    text = re.sub(r"(?<!\d)(\+82[- ]?|0)\d{1,2}[- .]?\d{3,4}[- .]?\d{4}(?!\d)", "[전화번호]", text)
    text = re.sub(r"https?://\S+|www\.\S+", "[링크]", text)
    return text.replace("\r\n", "\n").strip()


def family(tool):
    for name, pattern in (("ChatGPT", r"gpt|지피티|챗지"), ("Gemini", r"gemini|제미나이|제미니"), ("Claude", r"claude|클로드")):
        if re.search(pattern, tool, re.I):
            return name
    return "기타·미기재"


def period(value):
    if "이전" in value:
        return "2022년 11월 이전"
    return "2022년 11월 이후" if "이후" in value else "시기 모름"


def interval(k, n, z=1.96):
    """비율의 95% 오차 범위 (Wilson)"""
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def line(name, rows):
    k, n = sum(r["label"] == "ai" for r in rows), len(rows)
    if not n:
        return f"  {name}: 글 없음"
    lo, hi = interval(k, n)
    return f"  {name}: {k / n:.1%} ({n}개 중 {k}개, 95% 범위 {lo:.1%}~{hi:.1%})"


def verdict(rows, ok, bad):
    if not rows:
        return "잴 글이 없음"
    if len(rows) < MIN_ROWS:
        return "아직 모름 (글이 더 필요함)"
    lo, hi = interval(sum(r["label"] == "ai" for r in rows), len(rows))
    return "통과" if ok(lo, hi) else "미달" if bad(lo, hi) else "아직 모름 (글이 더 필요함)"


def main():
    ap = argparse.ArgumentParser(description="설문 CSV 로 오탐률·탐지율 재기")
    ap.add_argument("csv")
    ap.add_argument("--human", help="직접 쓴 글 열 이름에 들어 있는 말")
    ap.add_argument("--ai", help="AI 글 열 이름에 들어 있는 말")
    ap.add_argument("--model", default=str(ROOT / "models" / "wide.json"))
    ap.add_argument("--out", default=str(ROOT / "data" / "external" / "survey.jsonl"))
    ap.add_argument("--no-consent-column", action="store_true", help="동의를 다른 방법으로 받았을 때만 사용")
    args = ap.parse_args()
    if not Path(args.model).exists():
        sys.exit(f"모델 파일이 없습니다: {args.model} (scripts/train_wide.py 로 만드세요)")

    table = read_csv(args.csv)
    if len(table) < 2:
        sys.exit("응답이 없습니다.")
    header, answers = table[0], table[1:]
    col = find_columns(header, args)
    print("찾은 열")
    for kind, name in (("human", "직접 쓴 글"), ("ai", "AI 글"), ("period", "쓴 시기"), ("tool", "사용한 AI"), ("consent", "동의")):
        print(f"  {name}: " + (" / ".join(header[i].replace("\n", " ")[:40] for i in col[kind]) or "없음"))
    if not col["human"] and not col["ai"]:
        sys.exit("글이 든 열을 찾지 못했습니다. --human, --ai 로 열 이름을 알려주세요.")
    if not col["consent"] and not args.no_consent_column:
        sys.exit("동의 열이 없습니다. 동의를 다른 방법으로 받았다면 --no-consent-column 을 붙이세요.")

    rows, seen, skipped = [], set(), {"동의 안 함": 0, "중복": 0}
    for number, a in enumerate(answers, 1):
        cell = lambda i: a[i].strip() if i < len(a) else ""  # noqa: E731
        first = lambda kind: " ".join(cell(i) for i in col[kind])  # noqa: E731
        if col["consent"] and any(not cell(i) or re.search(r"않|아니|안 ?함|미동의|거부|^no", cell(i), re.I) for i in col["consent"]):
            skipped["동의 안 함"] += 1
            continue
        for label in ("human", "ai"):
            for i in col[label]:
                text = scrub(cell(i))
                key = re.sub(r"\s+", "", text)
                if not key:
                    continue
                if key in seen:
                    skipped["중복"] += 1
                    continue
                seen.add(key)
                rows.append({"id": f"survey-{number}-{i}", "label_true": label, "respondent": number, "text": text,
                             "group": period(first("period")) if label == "human" else family(first("tool"))})
    if not rows:
        sys.exit("쓸 수 있는 글이 없습니다.")

    js = subprocess.run(["node", "-e", NODE, str(Path(args.model).resolve())], input=json.dumps([r["text"] for r in rows]),
                        capture_output=True, text=True, check=False, cwd=ROOT)
    if js.returncode != 0:
        sys.exit("판단 실행 실패: " + js.stderr.strip()[-300:])
    for r, out in zip(rows, json.loads(js.stdout)):
        r.update(out)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(
        {"id": r["id"], "label": r["label_true"], "source": "survey", "respondent": r["respondent"], "group": r["group"], "text": r["text"]},
        ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    short = [r for r in rows if r["label"] == "short"]
    other = [r for r in rows if r["label"] != "short" and r["engine"] != "model"]
    used = [r for r in rows if r["label"] != "short" and r["engine"] == "model"]
    human, ai = ([r for r in used if r["label_true"] == k] for k in ("human", "ai"))
    print(f"\n응답 {len(answers)}개 · 글 {len(rows)}개 중 {len(used)}개로 측정")
    print(f"  뺀 것: 너무 짧음 {len(short)} · 한국어 아님 {len(other)} · " + " · ".join(f"{k} {v}" for k, v in skipped.items()))

    print("\n오탐률 (직접 쓴 글을 AI 로 의심한 비율, 낮을수록 좋음)")
    print(line("전체", human))
    for g in sorted({r["group"] for r in human}):
        print(line(g, [r for r in human if r["group"] == g]))
    print("\n탐지율 (AI 글을 AI 로 의심한 비율, 높을수록 좋음)")
    print(line("전체", ai))
    for g in sorted({r["group"] for r in ai}):
        print(line(g, [r for r in ai if r["group"] == g]))

    print("\n목표와 비교 (오차 범위까지 봄)")
    print(f"  오탐률 {MAX_FPR:.0%} 이하: " + verdict(human, lambda lo, hi: hi <= MAX_FPR, lambda lo, hi: lo > MAX_FPR))
    print(f"  탐지율 {MIN_RECALL:.0%} 이상: " + verdict(ai, lambda lo, hi: lo >= MIN_RECALL, lambda lo, hi: hi < MIN_RECALL))

    wrong = sorted((r for r in human if r["label"] == "ai"), key=lambda r: -r["score"])
    if wrong:
        print("\nAI 로 잘못 의심한 글")
        for r in wrong[:10]:
            print(f"  {r['id']} ({r['score']:.2f}) " + re.sub(r"\s+", " ", r["text"])[:60] + "…")
    print(f"\n정리한 글 저장: {out}")


if __name__ == "__main__":
    main()
