#!/usr/bin/env python3
"""
기준선 모델: 글자 n-gram TF-IDF + 로지스틱 회귀.

- 학습: data/train/{human,ai}.jsonl  (match_format.py 로 길이·형식을 맞춘 것)
        + data/raw/train_ai_manual.jsonl (ChatGPT·Gemini 웹에서 직접 만든 글, import_manual.py) 가 있으면 추가.
          AI 글이 사람 글보다 많아지므로 class_weight="balanced" 로 두 쪽 비중을 맞춘다
- 평가: data/eval/{human,ai}.jsonl   (학습에 절대 쓰지 않는 평가 세트)
- 학습 데이터 안에서 5-fold 교차검증, 그리고 "처음 보는 생성 모델" 일반화 검사(leave-one-generator-out)
- 브라우저에서 쓸 수 있도록 어휘·IDF·가중치를 JSON 으로 내보낸다 (models/baseline.json)

    .venv/bin/python scripts/train_baseline.py
"""
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent.parent
THRESHOLD = 0.5

# 문장 끝 어미를 하나의 기호로 바꿔 말투(존댓말/반말) 정보를 지운다.
# 학습 데이터의 사람 글은 반말(~었다), AI 글은 존댓말(~습니다)이 많아서,
# 지우지 않으면 모델이 "존댓말 = AI" 라는 지름길을 배운다. (브라우저에서도 같은 규칙을 쓴다)
ENDINGS = (
    "었습니다|했습니다|습니다|입니다|니다|세요|어요|아요|해요|에요|예요|네요|군요|죠|요|"
    "었다|했다|이다|었어|했어|거든|는데|다|어|야|지|네"
)
ENDING_RE = re.compile(r"([가-힣]+?)(" + ENDINGS + r")(?=[.!?…~]|[ \t]*(?:\n|$))")  # 문장 끝 어미만
ENDING_TOKEN = "⟨E⟩"


# 해시태그를 지운다. 링크드인 글은 해시태그를 다는 게 보통이라 사람 글에도 흔한데,
# 학습용 사람 글(벨로그)에는 거의 없어서(1% vs 직접 만든 AI 글 73%) 남기면 "해시태그 = AI" 를 배운다.
# 단어 머리의 # 만 지운다 (C# 같은 표기는 남김). 브라우저에서도 같은 규칙을 쓴다.
HASHTAG_RE = re.compile(r"(?<!\S)#[^\s#]+")


def preprocess(text):
    text = HASHTAG_RE.sub(" ", text)
    return ENDING_RE.sub(lambda m: m.group(1) + ENDING_TOKEN, text.lower())


MANUAL_AI = ROOT / "data" / "raw" / "train_ai_manual.jsonl"


def read_jsonl(path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def load(split):
    rows = []
    for label in ("human", "ai"):
        rows += read_jsonl(ROOT / "data" / split / f"{label}.jsonl")
    if split == "train" and MANUAL_AI.exists():
        from match_format import normalize  # noqa: PLC0415  (학습 글과 같은 문단 형식으로)
        rows += [{**r, "text": normalize(r["text"])} for r in read_jsonl(MANUAL_AI)]
    return rows


def make_model():
    return make_pipeline(
        TfidfVectorizer(
            analyzer="char_wb", ngram_range=(1, 4), min_df=2, max_features=10000,  # 50000 과 성능 같고 크기 1/5 (확장에 넣을 용량)
            sublinear_tf=True, preprocessor=preprocess,
        ),
        LogisticRegression(C=4.0, max_iter=2000, class_weight="balanced"),
    )


def xy(rows):
    return [r["text"] for r in rows], np.array([1 if r["label"] == "ai" else 0 for r in rows])


def report(name, y, p):
    pred = p >= THRESHOLD
    human, ai = y == 0, y == 1
    print(
        f"{name:28s} AUC {roc_auc_score(y, p):.3f} · 정확도 {np.mean(pred == y):.1%} · "
        f"AI 탐지율 {np.mean(pred[ai]):.1%} · 사람 오탐률 {np.mean(pred[human]):.1%}"
    )


def main():
    train, test = load("train"), load("eval")
    Xtr, ytr = xy(train)
    Xte, yte = xy(test)
    print(f"학습 {len(train)}개 (사람 {sum(ytr == 0)}, AI {sum(ytr == 1)}) · 평가 {len(test)}개\n")

    # 1) 학습 데이터 안에서 교차검증
    oof = np.zeros(len(ytr))
    for tr, va in StratifiedKFold(5, shuffle=True, random_state=0).split(Xtr, ytr):
        m = make_model().fit([Xtr[i] for i in tr], ytr[tr])
        oof[va] = m.predict_proba([Xtr[i] for i in va])[:, 1]
    report("학습 데이터 5-fold 교차검증", ytr, oof)

    # 2) 평가 세트 (진짜 성적)
    model = make_model().fit(Xtr, ytr)
    pte = model.predict_proba(Xte)[:, 1]
    report("평가 세트", yte, pte)

    groups = defaultdict(list)
    for r, p in zip(test, pte):
        if r["label"] == "ai":
            groups[r.get("generator", "?")].append(p >= THRESHOLD)
            groups[f"  문체: {r.get('style', '?')}"].append(p >= THRESHOLD)
    print("\n평가 세트 AI 글 그룹별 탐지율")
    for k, v in sorted(groups.items()):
        print(f"  {k:34s} {np.mean(v):.1%} ({sum(v)}/{len(v)})")

    # 3) 처음 보는 생성 모델에도 통하나: 한 모델의 글을 학습에서 빼고 그 모델 글로만 평가
    print("\n처음 보는 생성 모델 일반화 (해당 모델 글을 학습에서 제외)")
    for gen in sorted({r["generator"] for r in train if r["label"] == "ai"}):
        sub = [r for r in train if r.get("generator") != gen]
        m = make_model().fit(*xy(sub))
        held = [r for r in test if r["label"] == "human" or r.get("generator") == gen]
        if not any(r["label"] == "ai" for r in held):
            # 평가 세트에 없는 모델(직접 만든 GPT·Gemini 글)은 학습에서 뺀 그 글로 평가
            held = [r for r in test if r["label"] == "human"] + [r for r in train if r.get("generator") == gen]
        Xh, yh = xy(held)
        report(f"  {gen} 제외", yh, m.predict_proba(Xh)[:, 1])

    # 4) 가장 AI/사람 쪽으로 기우는 n-gram (해석용)
    vec, clf = model.named_steps["tfidfvectorizer"], model.named_steps["logisticregression"]
    vocab = vec.get_feature_names_out()
    order = np.argsort(clf.coef_[0])
    print("\nAI 쪽 n-gram:", " | ".join(repr(vocab[i]) for i in order[::-1][:25]))
    print("사람 쪽 n-gram:", " | ".join(repr(vocab[i]) for i in order[:25]))

    # 5) 브라우저용 내보내기
    out = ROOT / "models" / "baseline.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "type": "char_wb_tfidf_logreg",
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
