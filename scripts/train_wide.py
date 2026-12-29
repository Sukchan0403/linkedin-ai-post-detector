#!/usr/bin/env python3
"""
넓힌 데이터로 다시 학습하는 모델. train_baseline.py 와 같은 구조이고 데이터와 기준점만 다르다.

- 학습: 벨로그 사람 글 + Claude 글 + 직접 만든 ChatGPT·Gemini 글 (train_baseline 과 같음)
        + KatFish 에세이(학생 글, GPT-4o·Solar·Qwen·Llama 글) + 네이버 블로그 사람 글
        + ChatGPT·Gemini 일반 답변(ko_answers) 중 요청 단위 절반 + 한국어 위키백과 사람 글(collect_wiki.py)
- 일반 답변만 넣으면 "격식 있게 설명하는 글 = AI" 를 배워 사람이 쓴 논문 초록의 70% 를 AI 로 찍었다
  (2026-12-28). 그래서 같은 종류의 사람 글(위키백과 설명문)을 함께 넣는다. 답변의 나머지 절반은
  check_model.py 의 시험에만 쓴다 (answer_in_train 으로 나눔).
- Gemini API 학습용 링크드인 글(make_train_gemini.py, 시험용과 다른 주제). 웹에서 만든 글과 같이 제목 줄과
  굵게 표시를 지우고 넣는다 (import_manual.py 와 같은 정리)
- 답변 추가분(collect_answers_more.py)은 대화마다 3개까지. 답변만 늘리면 AI 게시글 탐지가 떨어져서, 사람 설명문·격식체도
  늘리고 AI 게시글을 3배로 반영하고 글자 조각도 3배로 했다. 조합은 시험 글이 아니라 교차검증으로 골랐다 (2026-12-29)
- 격식체 사람 글: 국민청원(collect_petitions.py) + 연설문 등 옛 격식체 글(collect_formal.py).
  이게 없으면 격식 있게 의견을 말하는 사람 글을 19% 나 AI 로 의심했다. 청원 글만 넣어도 연설문 오탐이
  18% → 6% 로 줄어, 한 종류의 말투만 외운 것은 아니다 (2026-12-29 실험).
- 짧은 글: 글마다 150~300자 조각 2개를 더해 학습한다. 긴 글로만 배우면 짧은 글 점수가 낮게 깔린다.
- 말투 바꾼 글: 존댓말 AI 글은 반말로, 반말 사람 글은 존댓말로 바꾼 사본을 양쪽에 똑같이 더한다.
  어미 중립화만으로는 "반말로 쓰라고 시킨 AI 글"을 87% 만 잡았다 (check_model 하한 90%).
- 사람 에세이는 3배로 반영한다. 논증 에세이가 설명형 답변과 비슷해 오탐이 났다 (31개 중 3개 → 1개).
- 주제·묶음 단위로 20% 를 학습에서 빼고 마지막 시험에만 쓴다
- 기준점: 학습용 사람 글 교차검증 점수에서 1% 만 넘는 값과 MIN_THRESHOLD 중 큰 값.
  교차검증 값은 학습 글과 같은 종류로만 잰 값이라, 처음 보는 글에서는 오탐이 더 나온다. 그래서 하한을 둔다.
  두 값을 모두 출력하고, 쓴 값을 JSON 의 threshold 로 저장한다

KatFish 와 블로그 데이터에는 이용 허가 조건이 적혀 있지 않다. 원문과 이 모델 파일은 배포하지 않는다.

    .venv/bin/python scripts/train_wide.py                      # → models/wide.json
    .venv/bin/python scripts/check_model.py models/wide.json    # 오탐 테스트
"""
import hashlib
import json
import re
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from match_format import normalize  # noqa: E402
from train_baseline import ENDING_RE, ENDING_TOKEN, HASHTAG_RE, xy  # noqa: E402
from train_baseline import make_model as make_baseline_model  # noqa: E402

RAW = ROOT / "data" / "raw"
ESSAY = RAW / "katfish_essay.jsonl"
BLOG = RAW / "naver_blog.jsonl"
KATFISH = "https://raw.githubusercontent.com/Shinwoo-Park/katfishnet/HEAD/katfish_dataset/essay.jsonl"
BLOG_ROWS = ("https://datasets-server.huggingface.co/rows?dataset=minpeter%2Fgeulgyeol-blog-korean"
             "&config=default&split=train&offset={}&length=100")
BLOG_OFFSETS = [1000, 180000, 350000, 520000, 700000, 880000, 1050000, 1230000, 1400000, 1600000]

MIN_CHARS, MAX_CHARS = 150, 700  # AI 에세이가 사람 에세이보다 길어서, 길이가 단서가 되지 않게 자른다
HUMAN_FPR = 0.01
# 실제 LinkedIn 피드 판정(2026-12-24~28, 한국어 974개)에서 "AI 의심" 대부분이 0.5~0.6 에 몰려 있었다.
# 2023년 이후 글 의심 비율: 기준 0.5 → 7.6%, 0.6 → 2.9%. 애매한 글을 의심으로 찍지 않으려고 하한을 둔다.
# 대가: 외부 ChatGPT·Gemini 게시글 탐지율 67% → 52% (기준 0.512 → 0.6)
# 2026-12-29: 답변·위키·짧은 조각을 넣은 뒤 시험 세트에서 0.6 은 사람 오탐 1.3%, 0.7 은 0.7%
# (처음 보는 답변 탐지 88% → 83%). 사람 오탐 1% 이하를 지키려고 0.7 로 올린다.
# 2026-12-29: 격식체 글을 넣자 사람 글 점수가 전체로 낮아져 1% 기준점이 0.7 이 됐다. 벨로그 사람 글 오탐이
# 0.7 에서 4/200, 0.8 에서 2/200 이라 0.8 로 둔다 (시험 글을 보고 고른 값이라 이 수치는 조금 후할 수 있다).
# 2026-12-29: 벨로그 사람 글 500개를 더 넣은 뒤 교차검증 값은 0.65 였다. 하한 0.7 이 적용돼 기준점 0.7
# (일반 답변 탐지 80.9%, 학습에서 뺀 벨로그 사람 글 오탐 1.2%).
# 2026-12-29: 하한을 0.8 로 올린다. V1 목표는 탐지 50% 이상·오탐 2% 이하라 탐지에 여유가 있고,
# 사람 글을 AI 로 잘못 찍는 쪽이 더 해롭다. 교차검증 기준 0.7 → 0.8: 사람 오탐 0.71% → 0.37%, AI 탐지 89.3% → 84.7%.
MIN_THRESHOLD = 0.8
VELOG_MORE = RAW / "train_human_more.jsonl"  # 벨로그 사람 글 추가분 (collect_velog.py, 평가 세트 작성자 제외)
PETITIONS = RAW / "petitions_ko.jsonl"
FORMAL = RAW / "formal_ko.jsonl"
WIKI_MORE, WIKI_MORE_COUNT = RAW / "wiki_ko_more.jsonl", 1500
ANSWERS_MORE, ANSWERS_PER_CHAT = RAW / "answers_more.jsonl", 3  # 긴 대화 하나의 말투만 배우지 않게
MAX_FEATURES = 30000
POST_AI_WEIGHT = 3
WIKI = RAW / "wiki_ko.jsonl"
ANSWERS = ROOT / "data" / "external" / "ko_answers.jsonl"
GEMINI = RAW / "train_ai_gemini.jsonl"
CHUNKS_PER_TEXT = 2
ESSAY_HUMAN_WEIGHT = 3
_ENDS = re.compile(r"[.!?…~]+[\"')\]]?(?=\s|$)|[다요](?=\s|$)")


def read(path):
    # 본문에 유니코드 줄바꿈이 있어서 splitlines() 를 쓰면 안 된다
    return [json.loads(l) for l in path.read_text(encoding="utf-8").split("\n") if l.strip()]


def get(url):
    with urllib.request.urlopen(url, timeout=40) as r:
        return r.read().decode("utf-8")


def fetch_missing():
    if not ESSAY.exists():
        ESSAY.write_text(get(KATFISH), encoding="utf-8")
    if not BLOG.exists():
        with ThreadPoolExecutor(5) as pool:
            pages = list(pool.map(lambda o: json.loads(get(BLOG_ROWS.format(o)))["rows"], BLOG_OFFSETS))
        rows = [{"id": f"blog-{x['row_idx']}", "label": "human", "source": "geulgyeol-blog", "text": x["row"]["text"].strip()}
                for page in pages for x in page]
        rows = [r for r in rows if len(r["text"]) < 3000 and len(re.findall("[가-힣]", r["text"])) / max(1, len(r["text"])) > 0.4]
        BLOG.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def make_model():
    """baseline 과 같은 구조에 글자 조각만 3배. 글 종류가 늘어 10000개로는 서로 자리를 뺏었다."""
    model = make_baseline_model()
    model.named_steps["tfidfvectorizer"].set_params(max_features=MAX_FEATURES)
    return model


def prompt_group(prompt):
    return "a:" + hashlib.sha256(prompt.encode()).hexdigest()[:12]


def answer_in_train(r):
    """ko_answers 를 요청 단위로 반씩 나눈다. True 면 학습, False 면 check_model.py 시험용."""
    key = r.get("prompt") or r["text"]
    return int(hashlib.sha256(key.encode()).hexdigest()[:12], 16) % 2 == 1


def chunk(text, rng, lo=150, hi=300):
    """문장 경계에서 lo~hi 자 조각 하나 (글 앞·중간 아무 데서나)."""
    starts = [0] + [m.end() for m in _ENDS.finditer(text) if m.end() < len(text) - lo]
    for _ in range(10):
        seg = text[rng.choice(starts):].lstrip()
        ends = [m.end() for m in _ENDS.finditer(seg) if lo <= m.end() <= hi]
        if ends:
            return seg[: rng.choice(ends)]
    return None


def fit_rows(rows, seed=0):
    """학습에 실제로 넣는 글: 사람 에세이 3배 + 글마다 짧은 조각. seed 가 같으면 결과도 같다 (check_model 재현용)."""
    import random  # noqa: PLC0415

    rng = random.Random(seed)
    out = []
    for r in rows:
        out += [r] * (ESSAY_HUMAN_WEIGHT if (r["kind"], r["label"]) == ("essay", "human") else 1)
    from check_model import TO_BANMAL, TO_JONDAE, register, swap_register  # noqa: PLC0415

    for r in rows:
        reg = register(r["full"])
        if r["label"] == "ai" and reg == "jondae":
            out.append({**r, "text": swap_register(r["text"], TO_BANMAL)})
        elif r["label"] == "human" and reg == "banmal":
            out.append({**r, "text": swap_register(r["text"], TO_JONDAE)})
    for r in rows:
        for _ in range(CHUNKS_PER_TEXT):
            c = chunk(r["full"], rng)
            if c:
                out.append({**r, "text": c})
    # 답변이 많아진 만큼 AI 게시글(벨로그 주제·직접 만든 글·Gemini 링크드인 글)의 비중을 지킨다
    return out + [r for r in out if r["label"] == "ai" and r["kind"] in ("velog", "manual", "gemini")] * (POST_AI_WEIGHT - 1)


def row(kind, label, group, text):
    text = normalize(text)
    return {"kind": kind, "label": label, "group": group, "full": text, "text": text[:MAX_CHARS]}


def load_wide():
    fetch_missing()
    rows = []
    for name in ("human", "ai"):
        for r in read(ROOT / "data" / "train" / f"{name}.jsonl"):
            rows.append(row("velog", r["label"], "v:" + (r.get("topic_of") or r["id"]), r["text"]))
    for r in read(RAW / "train_ai_manual.jsonl"):
        rows.append(row("manual", "ai", "v:" + r["topic_of"], r["text"]))
    for r in read(ESSAY):
        rows.append(row("essay", "ai" if r["label"] else "human", "e:" + r["topic"], r["text"]))
    for r in read(BLOG):  # 이어진 글은 같은 블로그일 수 있어 10개씩 묶는다
        rows.append(row("blog", "human", f"b:{int(r['id'].split('-')[1]) // 10}", r["text"]))
    for r in read(WIKI):
        rows.append(row("wiki", "human", "w:" + r["id"], r["text"]))
    # 시험용은 data/external 의 다른 글이다 (check_model.py)
    if VELOG_MORE.exists():
        # 벨로그 사람 글이 279개뿐이라, 격식체 글을 넣은 뒤 개발 블로그 사람 글 오탐이 늘었다 (기준 0.7 에서 2%)
        rows += [row("velog", "human", "v:@" + r["author"], r["text"]) for r in read(VELOG_MORE)]  # 작성자 단위로 나눔
    if PETITIONS.exists():
        rows += [row("petition", "human", "p:" + r["id"], r["text"]) for r in read(PETITIONS)]
    if FORMAL.exists():
        rows += [row("formal", "human", "f:" + r["title"], r["text"]) for r in read(FORMAL)]
    if WIKI_MORE.exists():  # 묶음 이름이 "x:" 라 아래 시험용 20% 에 들어가지 않는다
        rows += [row("wiki", "human", "x:" + r["id"], r["text"]) for r in read(WIKI_MORE)[:WIKI_MORE_COUNT]]
    if ANSWERS_MORE.exists():
        used = Counter()
        for r in read(ANSWERS_MORE):
            used[r["group"]] += 1
            if used[r["group"]] <= ANSWERS_PER_CHAT:
                rows.append(row("answer", "ai", r["group"], r["text"]))
    if GEMINI.exists():
        from collect_public import strip_chat  # noqa: PLC0415
        from import_manual import drop_title  # noqa: PLC0415

        for r in read(GEMINI):
            rows.append(row("gemini", "ai", "g:" + r["topic"], drop_title(strip_chat(r["text"]))))
    for r in read(ANSWERS):  # 학습 절반만. 나머지는 시험용이라 여기 넣지 않는다
        if answer_in_train(r):
            rows.append(row("answer", "ai", prompt_group(r.get("prompt") or r["text"]), r["text"]))
    rows = [r for r in rows if len(r["text"]) >= MIN_CHARS]
    # 종류마다 묶음의 20% 를 시험용으로 뺀다 (해시 순서라 다시 돌려도 같다)
    held = set()
    for prefix in "vebwg":
        groups = sorted({r["group"] for r in rows if r["group"][0] == prefix}, key=lambda g: hashlib.sha256(g.encode()).hexdigest())
        held.update(groups[: max(1, round(len(groups) * 0.2))])
    return [r for r in rows if r["group"] not in held], [r for r in rows if r["group"] in held]


def main():
    train, test = load_wide()
    print("학습", dict(Counter((r["kind"], r["label"]) for r in train)))
    X, y = xy(train)
    groups = np.array([r["group"] for r in train])

    oof = np.zeros(len(y))
    for tr, va in GroupKFold(5).split(X, y, groups):
        oof[va] = make_model().fit(*xy(fit_rows([train[i] for i in tr]))).predict_proba([X[i] for i in va])[:, 1]
    cv_threshold = round(float(np.quantile(oof[y == 0], 1 - HUMAN_FPR)), 3)
    threshold = max(MIN_THRESHOLD, cv_threshold)
    used = "교차검증 값" if threshold == cv_threshold else f"하한 MIN_THRESHOLD (교차검증 값 {cv_threshold} 이 더 낮음)"
    print(f"교차검증 AUC {roc_auc_score(y, oof):.3f} · 사람 글 {HUMAN_FPR:.0%} 기준점 {cv_threshold} · 하한 {MIN_THRESHOLD}")
    print(f"기준점 {threshold} ({used}) · 교차검증 사람 오탐 {np.mean(oof[y == 0] >= threshold):.2%} · AI 탐지율 {np.mean(oof[y == 1] >= threshold):.1%}")

    model = make_model().fit(*xy(fit_rows(train)))
    print("\n시험용으로 뺀 글 (기준점을 넘은 비율)")
    for kind, label in sorted({(r["kind"], r["label"]) for r in test}):
        rows = [r for r in test if (r["kind"], r["label"]) == (kind, label)]
        cut, full = (np.mean(model.predict_proba([r[k] for r in rows])[:, 1] >= threshold) for k in ("text", "full"))
        print(f"  {kind:7s}{label:6s}{len(rows):4d}개  700자까지 {cut:6.1%} · 전체 글 {full:6.1%}")

    vec, clf = model.named_steps["tfidfvectorizer"], model.named_steps["logisticregression"]
    out = ROOT / "models" / "wide.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "type": "char_wb_tfidf_logreg",
        "threshold": threshold,
        "preprocess": {"strip_regex": HASHTAG_RE.pattern, "ending_regex": ENDING_RE.pattern, "ending_token": ENDING_TOKEN, "lowercase": True},
        "ngram_range": list(vec.ngram_range),
        "vocab": {t: int(i) for t, i in vec.vocabulary_.items()},
        "idf": [round(float(x), 5) for x in vec.idf_],
        "coef": [round(float(x), 5) for x in clf.coef_[0]],
        "intercept": float(clf.intercept_[0]),
    }, ensure_ascii=False))
    print(f"\n모델 저장: {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
