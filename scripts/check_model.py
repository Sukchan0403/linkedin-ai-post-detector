#!/usr/bin/env python3
"""
학습한 모델(models/baseline.json)의 오탐 테스트.

JSON 만으로 점수를 계산한다(브라우저에서 쓸 계산과 같은 방식). 실패하면 종료 코드 1.
KNOWN_FAILING 에 든 항목은 실패해도 종료 코드에 반영하지 않는다(개선 목표로 걸어 둔 항목).

    .venv/bin/python scripts/check_model.py                     # models/baseline.json
    .venv/bin/python scripts/check_model.py models/wide.json    # 다른 모델 (JSON 에 threshold 가 있으면 그 기준점 사용)

검사 항목
  1. 평가 세트: 사람 글 오탐률, 존댓말 사람 글 오탐률, AI 탐지율
  2. 알려진 오탐 회귀: 과거에 AI 로 잘못 찍힌 사람 글이 다시 찍히지 않는지
  3. 말투 바꾸기: 사람 반말 글 → 존댓말로 바꿔도 오탐이 늘지 않는지, AI 존댓말 글 → 반말로 바꿔도 잡히는지
  4. 내보내기 검증: JSON 점수 == scikit-learn 모델 점수, 브라우저 JS(src/model.js) 점수 == JSON 점수
  4-1. 기호 정리: 벨로그식 기호(.., ~, -, 괄호)를 정리한 사람 글도 오탐이 늘지 않는지
       (모델이 "사람 = 이런 기호" 를 단서로 쓰지 않는지)
  5. 처음 보는 생성 모델: ChatGPT·Gemini 한국어 글 탐지율 (data/external, prepare_public.py 로 생성)
     일반 답변은 wide 모델이 요청 단위 절반을 학습에 쓰므로, 나머지 절반(train_wide.answer_in_train)만 잰다
  6. (wide 모델) 학습에서 뺀 사람 글: 벨로그·블로그·에세이·위키백과 오탐률
  7. 원문 길이 그대로의 사람 글(벨로그 평가 글 원문). 확장은 글을 자르지 않고 700자 구간 중간값으로 판정한다
     (src/judge.js 의 windowScore = 여기 window_score). 1~3 의 평가 글은 길이를 맞춰 잘라 둔 글이다.
  8. Gemini API 로 만든 시험용 링크드인 글 (make_test_gemini.py, 학습에 안 씀)
  9. (wide 모델) 2022년 11월 이전 국민청원 글 오탐률 (collect_petitions.py, 학습에 안 쓴 글)
 10. (wide 모델) 연설문·담화문 같은 격식체 사람 글 오탐률 (collect_formal.py, 학습에 안 쓴 문서)
"""
import json
import math
import subprocess
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

LIMITS = {
    "human_fpr": 0.01,  # 사람 글 오탐률 상한
    "jondae_human_fpr": 0.02,  # 존댓말 사람 글 오탐률 상한
    "ai_recall": 0.95,  # AI 탐지율 하한
    "swapped_human_fpr": 0.02,  # 존댓말로 바꾼 사람 글 오탐률 상한 (말투 편향이 있던 모델은 2.9%)
    "swapped_ai_recall": 0.90,  # 반말로 바꾼 AI 글 탐지율 하한
    "tidied_human_fpr": 0.02,  # 기호 정리한 사람 글 오탐률 상한 (2026-12-24 모델 1.0%)
    "external_post_recall": 0.80,  # ChatGPT·Gemini 한국어 게시글 탐지율 하한
    "external_answer_recall": 0.80,  # ChatGPT·Gemini 한국어 일반 답변 탐지율 하한 (2026-12-29 모델 84.3%)
    "wide_human_fpr": 0.02,  # wide 시험용 사람 글(블로그·에세이·위키) 종류별 오탐률 상한
    "petition_human_fpr": 0.02,  # 2022년 11월 이전 국민청원 글 오탐률 상한 (V1 목표와 같은 값)
    "formal_human_fpr": 0.02,  # 격식체 사람 글 오탐률 상한 (2026-12-29 이전 모델 18%)
    "full_length_human_fpr": 0.01,  # 원문 길이 벨로그 사람 글 오탐률 상한
    "gemini_post_recall": 0.85,  # Gemini API 시험용 링크드인 글 탐지율 하한
}

# 지금 모델이 통과하지 못하는 것을 알고 걸어 둔 목표. 통과하기 시작하면 여기서 빼서 정식 검사로 만든다.
# baseline.json 은 Claude 글로만 학습해 외부 탐지율 2개를 통과하지 못한다. wide.json 에서는 정식 검사.
KNOWN_FAILING = {"external_post_recall", "external_answer_recall"}

EXTERNAL = {
    "external_post_recall": ("ChatGPT·Gemini 한국어 게시글", "ko_posts.jsonl"),
    "external_answer_recall": ("ChatGPT·Gemini 한국어 일반 답변 (학습에 안 쓴 절반)", "ko_answers.jsonl"),
}

# 존댓말 때문에 AI 로 잘못 찍혔던 사람 글 (2026-12-24 확인). 평가 세트 글이므로 학습에는 넣지 않는다.
KNOWN_FALSE_POSITIVES = [
    "https://velog.io/@dhmgmhw/%ED%9B%84%EA%B8%B0",
    "https://velog.io/@idw5780/codeitzzang",
    "https://velog.io/@juko/SSAFY%EC%97%90-%EC%A7%80%EC%9B%90%ED%95%B4%EC%95%BC%ED%95%98%EB%8A%94-10%EA%B0%80%EC%A7%80-%EC%9D%B4%EC%9C%A0",
]

JS_SCORE = """
const fs = require('fs');
const m = require(process.cwd() + '/src/model.js').create(JSON.parse(fs.readFileSync(process.argv[1], 'utf8')));
const texts = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map(m.score)));
"""

JS_WINDOW = """
const fs = require('fs');
const m = require(process.cwd() + '/src/model.js').create(JSON.parse(fs.readFileSync(process.argv[1], 'utf8')));
const { windowScore } = require(process.cwd() + '/src/judge.js');
const texts = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map((t) => windowScore(m, t))));
"""

HON = ("니다", "세요", "어요", "아요", "해요", "에요", "예요", "죠", "네요", "까요", "군요", "요")

TO_JONDAE = [
    ("했다", "했습니다"), ("었다", "었습니다"), ("았다", "았습니다"), ("였다", "였습니다"),
    ("이다", "입니다"), ("한다", "합니다"), ("된다", "됩니다"), ("있다", "있습니다"),
    ("없다", "없습니다"), ("같다", "같습니다"), ("싶다", "싶습니다"), ("겠다", "겠습니다"),
]
TO_BANMAL = [
    ("했습니다", "했다"), ("었습니다", "었다"), ("았습니다", "았다"), ("였습니다", "였다"),
    ("입니다", "이다"), ("합니다", "한다"), ("됩니다", "된다"), ("있습니다", "있다"),
    ("없습니다", "없다"), ("겠습니다", "겠다"), ("습니다", "다"), ("해요", "해"), ("어요", "어"),
    ("아요", "아"), ("에요", "야"), ("예요", "야"), ("세요", "셔"), ("네요", "네"),
]


def tidy_symbols(text):
    """벨로그 글에 흔한 기호를 정리한다: 말줄임·물결 → 마침표, 목록·문장 안 하이픈, 짧은 괄호 덧말 제거."""
    text = re.sub(r"\.{2,}|…|~+", ".", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", "", text)
    text = re.sub(r"\s+-\s+", ", ", text)
    text = re.sub(r"\s*\([^()\n]{0,40}\)", "", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def swap_register(text, table):
    for src, dst in table:
        text = re.sub(src + r"(?=[.!?…~]|[ \t]*(?:\n|$))", dst, text)
    return text


def register(text):
    ends = re.findall(r"([가-힣]{1,3})[.!?]+(?:\s|$)", text)
    if not ends:
        return "none"
    return "jondae" if sum(e.endswith(HON) for e in ends) / len(ends) >= 0.5 else "banmal"


WINDOW, MODEL_MIN_CHARS = 700, 150
SENTENCE_END = re.compile(r"[.!?…~]+(?=\s|$)|[다요](?=\s|$)")


def js_normalize(raw):
    """src/detector.js normalize 중 LinkedIn 화면 흔적을 뺀 부분 (평가 글에는 그 흔적이 없다)."""
    text = re.sub(r"[ \t]+", " ", raw.replace("\r", ""))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def cut_at(text, n):
    if len(text) <= n:
        return text
    head = text[:n]
    ends = [m.end() for m in SENTENCE_END.finditer(head)]
    return head[: ends[-1]] if ends else head


def windows(text):
    out, rest = [], text
    while rest:
        piece = cut_at(rest, WINDOW)
        out.append(piece)
        rest = rest[len(piece):].lstrip()
        if len(rest) < MODEL_MIN_CHARS:
            break
    return out


class JsonModel:
    """models/baseline.json 으로 scikit-learn TfidfVectorizer(char_wb) + LogisticRegression 을 재현."""

    def __init__(self, path):
        m = json.loads(Path(path).read_text())
        self.threshold = m.get("threshold", 0.5)
        self.lo, self.hi = m["ngram_range"]
        self.vocab, self.idf, self.coef, self.b = m["vocab"], m["idf"], m["coef"], m["intercept"]
        pp = m["preprocess"]
        self.ending_re, self.token, self.lower = re.compile(pp["ending_regex"]), pp["ending_token"], pp["lowercase"]
        self.strip_re = re.compile(pp["strip_regex"]) if pp.get("strip_regex") else None

    def preprocess(self, text):
        if self.strip_re:
            text = self.strip_re.sub(" ", text)
        if self.lower:
            text = text.lower()
        return self.ending_re.sub(lambda g: g.group(1) + self.token, text)

    def ngrams(self, text):
        # sklearn _char_wb_ngrams 와 동일
        for w in self.preprocess(text).split():
            w = " " + w + " "
            for n in range(self.lo, self.hi + 1):
                offset = 0
                yield w[offset : offset + n]
                while offset + n < len(w):
                    offset += 1
                    yield w[offset : offset + n]
                if offset == 0:
                    break

    def window_score(self, text):
        """src/judge.js windowScore 와 같은 계산: 700자 구간 점수의 중간값."""
        scores = sorted(self.score(w) for w in windows(text))
        k = len(scores)
        return scores[k // 2] if k % 2 else (scores[k // 2 - 1] + scores[k // 2]) / 2

    def score(self, text):
        tf = Counter(self.vocab[g] for g in self.ngrams(text) if g in self.vocab)
        vec = {i: (1 + math.log(c)) * self.idf[i] for i, c in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        z = self.b + sum(v / norm * self.coef[i] for i, v in vec.items())
        return 1 / (1 + math.exp(-z))


def main():
    from train_baseline import load, make_model, xy  # noqa: PLC0415

    path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "models" / "baseline.json"
    model = JsonModel(path)
    limit = model.threshold
    print(f"{path.name} · 기준점 {limit}\n")
    test = load("eval")
    humans = [r for r in test if r["label"] == "human"]
    ais = [r for r in test if r["label"] == "ai"]
    flagged = lambda rows, f=lambda t: t: [model.window_score(f(r["text"])) >= limit for r in rows]  # noqa: E731
    rate = lambda xs: sum(xs) / max(1, len(xs))  # noqa: E731

    results, failures, known, fixed = [], [], [], []

    def check(name, value, ok, detail="", key=None):
        if key in KNOWN_FAILING and path.stem != "wide":
            (fixed if ok else known).append(name)
            mark = "✔" if ok else "✖ (알려진 실패)"
        else:
            if not ok:
                failures.append(name)
            mark = "✔" if ok else "✖"
        results.append((mark, name, value, detail))

    hf = rate(flagged(humans))
    check("사람 글 오탐률", f"{hf:.1%}", hf <= LIMITS["human_fpr"], f"상한 {LIMITS['human_fpr']:.0%}")
    jh = [r for r in humans if register(r["text"]) == "jondae"]
    jf = rate(flagged(jh))
    check(f"존댓말 사람 글 오탐률 ({len(jh)}개)", f"{jf:.1%}", jf <= LIMITS["jondae_human_fpr"], f"상한 {LIMITS['jondae_human_fpr']:.0%}")
    ar = rate(flagged(ais))
    check("AI 탐지율", f"{ar:.1%}", ar >= LIMITS["ai_recall"], f"하한 {LIMITS['ai_recall']:.0%}")

    by_url = {r.get("url"): r for r in humans}
    for url in KNOWN_FALSE_POSITIVES:
        r = by_url.get(url)
        if r is None:
            check(f"회귀: {url[-30:]}", "평가 세트에 없음", False)
            continue
        s = model.score(r["text"])
        check(f"회귀: {r['title'][:24]}", f"{s:.2f}", s < limit, f"{limit} 미만이어야 함")

    bh = [r for r in humans if register(r["text"]) == "banmal"]
    sf = rate(flagged(bh, lambda t: swap_register(t, TO_JONDAE)))
    check(f"반말 사람 글 → 존댓말로 바꿔도 오탐 없음 ({len(bh)}개)", f"{sf:.1%}", sf <= LIMITS["swapped_human_fpr"],
          f"상한 {LIMITS['swapped_human_fpr']:.0%}")
    ja = [r for r in ais if register(r["text"]) == "jondae"]
    sr = rate(flagged(ja, lambda t: swap_register(t, TO_BANMAL)))
    check(f"존댓말 AI 글 → 반말로 바꿔도 탐지 ({len(ja)}개)", f"{sr:.1%}", sr >= LIMITS["swapped_ai_recall"],
          f"하한 {LIMITS['swapped_ai_recall']:.0%}")

    tf = rate(flagged(humans, tidy_symbols))
    check("기호(.., ~, -, 괄호) 정리한 사람 글 오탐률", f"{tf:.1%}", tf <= LIMITS["tidied_human_fpr"],
          f"상한 {LIMITS['tidied_human_fpr']:.0%}")

    if path.stem == "wide":
        from train_wide import fit_rows, load_wide  # noqa: PLC0415
        from train_wide import make_model  # noqa: PLC0415  (baseline 과 글자 조각 수가 다르다)
        train, wide_test = load_wide()
        train = fit_rows(train)
        for kind in ("velog", "blog", "essay", "wiki"):
            rows = [r for r in wide_test if (r["kind"], r["label"]) == (kind, "human")]
            v = rate(flagged(rows))
            check(f"학습에서 뺀 {kind} 사람 글 오탐률 ({len(rows)}개)", f"{v:.1%}", v <= LIMITS["wide_human_fpr"],
                  f"상한 {LIMITS['wide_human_fpr']:.0%}")
    else:
        train = load("train")
    sk = make_model().fit(*xy(train))
    sample = [r["text"] for r in test[::20]]
    diff = max(abs(a - model.score(t)) for a, t in zip(sk.predict_proba(sample)[:, 1], sample))
    check("JSON 점수 == scikit-learn 점수", f"최대 차이 {diff:.1e}", diff < 1e-3)

    # 브라우저 계산(src/model.js)도 같은 점수를 내는지. 이모지·해시태그·C#·줄바꿈이 든 글도 함께 본다.
    extra = ["C#으로 만든 사이드 프로젝트 회고입니다 🚀\n\n정말 많이 배웠어요!!\n#개발자 #회고",
             "오늘은 짧게.. 배포하다 터졌다 ㅋㅋ\r\n내일 다시 해야지~", "👍🏻 좋은 글 감사합니다\u2028다음 편도 기대돼요"]
    texts = [r["text"] for r in test[::10]] + extra
    js = subprocess.run(
        ["node", "-e", JS_SCORE, str(path)],
        input=json.dumps(texts), capture_output=True, text=True, check=False, cwd=ROOT,
    )
    if js.returncode != 0:
        check("JS 점수 == JSON 점수", "node 실행 실패", False, js.stderr.strip()[-200:])
    else:
        jdiff = max(abs(a - model.score(t)) for a, t in zip(json.loads(js.stdout), texts))
        check(f"JS 점수 == JSON 점수 ({len(texts)}개)", f"최대 차이 {jdiff:.1e}", jdiff < 1e-6)

    raw_humans = ROOT / "data" / "raw" / "eval_human_200.jsonl"
    if raw_humans.exists():
        rows = [json.loads(l) for l in raw_humans.read_text().split("\n") if l.strip()]
        texts_full = [js_normalize(r["text"]) for r in rows]
        v = rate([model.window_score(t) >= limit for t in texts_full])
        check(f"원문 길이 벨로그 사람 글 오탐률 ({len(rows)}개, 중앙값 {sorted(map(len, texts_full))[len(rows) // 2]}자)",
              f"{v:.1%}", v <= LIMITS["full_length_human_fpr"], f"상한 {LIMITS['full_length_human_fpr']:.0%}")
        js = subprocess.run(["node", "-e", JS_WINDOW, str(path)], input=json.dumps(texts_full[:40]),
                            capture_output=True, text=True, check=False, cwd=ROOT)
        if js.returncode != 0:
            check("JS 구간 점수 == Python 구간 점수", "node 실행 실패", False, js.stderr.strip()[-200:])
        else:
            wdiff = max(abs(a - model.window_score(t)) for a, t in zip(json.loads(js.stdout), texts_full[:40]))
            check("JS 구간 중간값 == Python 구간 중간값 (긴 글 40개)", f"최대 차이 {wdiff:.1e}", wdiff < 1e-6)

    for label, name, key, script in (
        ("2022년 11월 이전 국민청원 사람 글", "petitions_ko.jsonl", "petition_human_fpr", "collect_petitions.py"),
        ("격식체(연설문 등) 사람 글", "formal_ko.jsonl", "formal_human_fpr", "collect_formal.py"),
    ):
        if path.stem != "wide":
            break
        src = ROOT / "data" / "external" / name
        if not src.exists():
            results.append(("–", f"{label} 오탐률", "건너뜀", f"{script} 를 먼저 실행"))
            continue
        texts_h = [js_normalize(json.loads(l)["text"]) for l in src.read_text(encoding="utf-8").split("\n") if l.strip()]
        hits = [model.window_score(t) >= limit for t in texts_h if len(t) >= 150]  # 확장도 150자 미만은 판단하지 않는다
        v = rate(hits)
        check(f"{label} 오탐률 ({len(hits)}개)", f"{v:.1%}", v <= LIMITS[key], f"상한 {LIMITS[key]:.0%} · {sum(hits)}개 의심")

    gem = ROOT / "data" / "external" / "gemini_posts.jsonl"
    if gem.exists():
        rows = [json.loads(l) for l in gem.read_text().split("\n") if l.strip()]
        hits = [model.window_score(js_normalize(r["text"])) >= limit for r in rows]
        by = {}
        for r, hit in zip(rows, hits):
            by.setdefault(r.get("generator", "?"), []).append(hit)
        detail = ", ".join(f"{g} {sum(v)}/{len(v)}" for g, v in sorted(by.items()))
        v = rate(hits)
        check(f"Gemini API 시험용 링크드인 글 탐지율 ({len(rows)}개)", f"{v:.1%}", v >= LIMITS["gemini_post_recall"],
              f"하한 {LIMITS['gemini_post_recall']:.0%} · {detail}")

    from match_format import normalize  # noqa: PLC0415

    for key, (label, name) in EXTERNAL.items():
        ext = ROOT / "data" / "external" / name
        if not ext.exists():
            results.append(("–", label, "건너뜀", "collect_public.py → prepare_public.py 를 먼저 실행"))
            continue
        rows = [json.loads(l) for l in ext.read_text().split("\n") if l.strip()]
        if key == "external_answer_recall":
            from train_wide import answer_in_train  # noqa: PLC0415
            rows = [r for r in rows if not answer_in_train(r)]
        hits = [model.window_score(normalize(r["text"])) >= limit for r in rows]
        by_family = {}
        for r, hit in zip(rows, hits):
            by_family.setdefault(r.get("family", "?"), []).append(hit)
        families = ", ".join(f"{f} {rate(v):.0%}/{len(v)}개" for f, v in sorted(by_family.items()))
        value = rate(hits)
        check(f"{label} 탐지율 ({len(rows)}개)", f"{value:.1%}", value >= LIMITS[key],
              f"하한 {LIMITS[key]:.0%} · {families}", key=key)

    for mark, name, value, detail in results:
        print(f"{mark} {name}: {value}" + (f"  ({detail})" if detail else ""))
    checked = sum(1 for r in results if r[0] != "–")
    print(f"\n{checked - len(failures) - len(known)}/{checked} 통과", end="")
    print(f" · 알려진 실패 {len(known)}개 (종료 코드에 반영 안 함)" if known else "")
    for name in fixed:
        print(f"※ '{name}' 이(가) 이제 통과합니다. KNOWN_FAILING 에서 빼서 정식 검사로 바꾸세요.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
