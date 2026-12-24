#!/usr/bin/env python3
"""
collect_public.py 로 모은 글에서 "문체가 아닌 단서"를 줄여 학습·시험용으로 나눈다.

    python3 scripts/prepare_public.py

- data/en/{train,eval}/{human,ai}.jsonl  영어. 사람:AI = 1:1, 길이 분포와 표기를 맞춤.
      사람은 작성자, AI 는 요청(prompt) 단위로 나눠 같은 출처가 양쪽에 들어가지 않는다.
- data/external/ko_posts.jsonl           한국어 ChatGPT·Gemini 게시글형 글. 시험 전용.
- data/external/ko_answers.jsonl         한국어 설명형 답변. 시험 전용 (학습에 넣으면 "설명문 = AI"를 배운다).
"""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
EVAL_SHARE = 0.35
MIN_CHARS = 300

# 사람 원문을 고친 글(정답이 섞임), 요약·번역·문제 풀이, 소설은 "AI 가 쓴 게시글"이 아니다
NOT_POST = re.compile(
    r"다듬|교정|수정|요약|번역|자막|바꿔|새로운 글로|보완|사실인가|소설|챕터|우화|트릭|줄글|편집장|나레이션|작성중이야"
)
BAD_ANSWER = re.compile(r"^(죄송|정답)|정답은|[①-⑤]")


def load(name):
    return [json.loads(l) for l in (RAW / name).read_text().split("\n") if l.strip()]


def save(path, rows):
    path = ROOT / "data" / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{path.relative_to(ROOT)}: {len(rows)}개")


def h(s):
    return int(hashlib.sha1(s.encode()).hexdigest(), 16)


def clean_en(text):
    """수집 과정에서 한쪽에만 생긴 흔적(줄바꿈, 태그 주변 두 칸 공백, 링크, 따옴표 모양)을 양쪽에서 똑같이 없앤다."""
    text = re.sub(r"https?://\S+|\blnkd\.in/\S+|\bwww\.\S+", " ", text)
    text = re.sub(r"\bhashtag\s+(?=#)", "", text, flags=re.I)
    text = re.sub(r"(?m)^\s*(#{1,6}\s+|[-*•]\s+)", "", text)
    text = re.sub(r"#\w+", " ", text)
    text = text.translate(str.maketrans("“”‘’", "\"\"''")).replace("…", "...")
    text = re.sub(r"\*+", "", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\s+([,.!?;:])", r"\1", text).strip()


def cut(text, target):
    """target 글자 이하의 마지막 문장 끝에서 자른다."""
    if len(text) <= target:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?][\"')]*(?=\s)", text[: target + 1])]
    return text[: ends[-1]] if ends else None


def split_groups(rows, key):
    """그룹(작성자/요청) 단위로 eval 을 EVAL_SHARE 만큼 채우고 나머지를 train 으로 둔다."""
    groups = {}
    for r in rows:
        groups.setdefault(r[key], []).append(r)
    train, evals = [], []
    for g in sorted(groups, key=h):
        (evals if len(evals) < len(rows) * EVAL_SHARE else train).extend(groups[g])
    return train, evals


def pair_lengths(humans, ais):
    """AI 글마다 길이가 가장 비슷한 사람 글을 하나 고르고, 둘 다 짧은 쪽 길이에 맞춰 자른다."""
    pool, out_h, out_a = list(humans), [], []
    for a in sorted(ais, key=lambda r: h(r["id"])):
        if not pool:
            break
        m = min(pool, key=lambda r: abs(len(r["text"]) - len(a["text"])))
        target = min(len(m["text"]), len(a["text"]))
        th, ta = cut(m["text"], target), cut(a["text"], target)
        if not th or not ta or min(len(th), len(ta)) < MIN_CHARS * 0.7:
            continue
        pool.remove(m)
        out_h.append({**m, "text": th})
        out_a.append({**a, "text": ta})
    return out_h, out_a


def main():
    clean = lambda rows: [r for r in ({**r, "text": clean_en(r["text"])} for r in rows) if len(r["text"]) >= MIN_CHARS]
    humans = split_groups(clean(load("linkedin_human_en.jsonl")), "author")
    ais = split_groups(clean(load("ai_chatgpt_gemini_en.jsonl")), "prompt")
    for name, hs, as_ in zip(("train", "eval"), humans, ais):
        hs, as_ = pair_lengths(hs, as_)
        save(f"en/{name}/human.jsonl", hs)
        save(f"en/{name}/ai.jsonl", as_)

    posts = [r for r in load("ai_chatgpt_gemini_ko.jsonl")
             if not NOT_POST.search(r["prompt"]) and not BAD_ANSWER.search(r["text"])]
    save("external/ko_posts.jsonl", posts)
    save("external/ko_answers.jsonl",
         [r for r in load("ai_chatgpt_gemini_ko_answers.jsonl") if not BAD_ANSWER.search(r["text"])])


if __name__ == "__main__":
    main()
