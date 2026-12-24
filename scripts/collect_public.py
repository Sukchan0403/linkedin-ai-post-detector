#!/usr/bin/env python3
"""
공개 데이터셋에서 (1) ChatGPT 이전 사람 LinkedIn 글, (2) ChatGPT·Gemini 가 쓴 글을 모은다.
LinkedIn 사이트는 직접 긁지 않는다. 결과는 data/raw/ 에만 저장한다 (gitignore).

    python3 scripts/collect_public.py

주의: Kaggle 사람 글은 원본에서 줄바꿈이 사라져 있다. AI 글과 비교할 때는 양쪽 모두
줄바꿈을 없애야 "줄바꿈 유무"가 정답을 알려주는 일이 없다.

출처
- 사람(영어)   Kaggle shreyasajal/linkedin-influencers-data  2021-09-06 갱신, ODbL
- AI(영어)     HF eloquend/chatgpt-claude-gemini-linkedin-posts  CC BY 4.0
- AI(한/영)    HF lmarena-ai/arena-human-preference-100k·140k, allenai/WildChat-1M
               실제 사용자 요청에 대한 답변 중 글쓰기 요청의 산문만 남긴다
"""
import csv
import hashlib
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "cache"
KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/shreyasajal/linkedin-influencers-data"
ELOQUEND = "https://huggingface.co/datasets/eloquend/chatgpt-claude-gemini-linkedin-posts/resolve/main/drafts.csv"
ROWS_API = "https://datasets-server.huggingface.co/"
A100, A140 = "lmarena-ai/arena-human-preference-100k", "lmarena-ai/arena-human-preference-140k"
WILD = "allenai/WildChat-1M"

HUMAN_PER_AUTHOR = 20
MIN_CHARS, MAX_CHARS = 300, 3000
MIN_CHARS_KO = 200
# 글 앞뒤에 붙는 챗봇 말과, 채워 넣지 않은 빈칸 양식
PREAMBLE = re.compile(r"^(물론|네[,.! ]|알겠|좋습니다|다음은|아래는|여기|Sure|Certainly|Of course|Absolutely|Here('s| is| are))|:$", re.I)
EPILOGUE = re.compile(r"^(이 글은|이 글이|위 글|필요하시면|추가로|도움이 되|수정이 필요|Feel free|Let me know|I hope this|Would you like)", re.I)
PLACEHOLDER = re.compile(r"\[[^\]\n]{2,60}\](?!\()|\bO{2,}\b|○○|(?<!\w)X{2,}(?!\w)")
WRITING_KO = re.compile(
    r"(글|에세이|수필|후기|포스팅|포스트|블로그|인스타|링크드인|스레드|칼럼|소감문?|자기소개서?|자소서|편지|연설문|기사|홍보문?|원고|회고|독후감|감상문|일기)"
    r".{0,40}(써|쓰|작성|만들|적어|다듬|바꿔|수정|완성)", re.S)
LINKEDIN = re.compile(r"linked\s?in|링크드인", re.I)
POST_REQUEST = re.compile(r"\b(post|write|draft|rewrite|caption)\b|글|포스|써|작성", re.I)


def get(url):
    """캐시된 GET. 같은 요청은 다시 받지 않는다."""
    path = CACHE / hashlib.sha1(url.encode()).hexdigest()
    if path.exists():
        return path.read_bytes()
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read()
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(body)
            tmp.rename(path)
            return body
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
        except OSError:
            if attempt == 4:
                raise
        time.sleep(3 * (attempt + 1))


def pages(kind, dataset, limit=None, **params):
    def page(offset):
        q = dict(dataset=dataset, config="default", split="train", offset=offset, length=100, **params)
        return json.loads(get(f"{ROWS_API}{kind}?{urllib.parse.urlencode(q)}"))

    def safe(offset):
        try:
            return page(offset)["rows"]
        except Exception as e:  # noqa: BLE001
            print(f"  페이지 실패 {dataset} {kind} offset={offset}: {e}", file=sys.stderr)
            return []

    try:
        first = page(0)
    except Exception as e:  # noqa: BLE001
        print(f"  조회 실패 {dataset} {kind}: {e}", file=sys.stderr)
        return []
    total = min(first["num_rows_total"], limit or 10**9)
    with ThreadPoolExecutor(3) as ex:
        rest = list(ex.map(safe, range(100, total, 100)))
    rows = [r["row"] for part in [first["rows"], *rest] for r in part]
    print(f"  {dataset} {kind}: {len(rows)}행 받음 (대상 {total}행)")
    return rows


def family(model):
    m = model.lower()
    if re.match(r"(chatgpt|gpt-(3|4|5|6)|o[134](-|$))", m):
        return "chatgpt"
    return "gemini" if m.startswith("gemini") else None


def message_text(msg):
    c = msg["content"]
    return c if isinstance(c, str) else "\n".join(x.get("text") or "" for x in c if x.get("type") == "text")


def hangul_ratio(text):
    letters = re.findall(r"[^\W\d_]", text)
    return len(re.findall(r"[가-힣]", text)) / len(letters) if letters else 0


def strip_chat(text):
    """챗봇 머리말·꼬리말과 굵게 표시를 지운다 (LinkedIn 글에는 마크다운이 안 보인다)."""
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    paras = [p.strip() for p in re.split(r"\n\s*\n", text)]
    paras = [p for p in paras if p and not re.fullmatch(r"[-*_=]{3,}", p)]
    if len(paras) > 1 and len(paras[0]) < 150 and PREAMBLE.search(paras[0]):
        paras = paras[1:]
    if len(paras) > 1 and EPILOGUE.search(paras[-1]):
        paras = paras[:-1]
    return "\n\n".join(paras)


def prose(text):
    """글 본문으로 쓸 수 있으면 돌려주고, 코드·표·목차형 답변이면 None."""
    if "```" in text or PLACEHOLDER.search(text):
        return None
    text = strip_chat(text.replace("\r", ""))
    lines = [l for l in text.split("\n") if l.strip()]
    low = MIN_CHARS_KO if hangul_ratio(text) > 0.6 else MIN_CHARS
    if not lines or not low <= len(text) <= MAX_CHARS:
        return None
    if sum(l.lstrip().startswith("|") for l in lines) > 1:
        return None
    listy = sum(bool(re.match(r"\s*([-*•]\s|\d+[.)]\s|#{1,6}\s)", l)) for l in lines)
    return None if listy / len(lines) > 0.4 else text


def chat_rows(row, dataset):
    """대화 한 줄에서 (모델, 첫 요청, 첫 답변)을 꺼낸다."""
    if "conversation" in row:
        sides = [(row["model"], row["conversation"])]
    else:
        sides = [(row["model_a"], row["conversation_a"]), (row["model_b"], row["conversation_b"])]
    for model, conv in sides:
        conv = json.loads(conv) if isinstance(conv, str) else conv
        if family(model) and len(conv) >= 2:
            yield model, message_text(conv[0]), message_text(conv[1])


def collect_chats():
    jobs = [
        ("ko", "filter", A100, {"where": "\"language\"='Korean'"}, None),
        ("ko", "filter", A140, {"where": "\"language\"='ko'"}, None),
        ("ko", "filter", WILD, {"where": "\"language\"='Korean'"}, None),
        ("en", "search", A100, {"query": "linkedin post"}, 600),
        ("en", "search", A140, {"query": "linkedin post"}, 600),
        ("en", "search", WILD, {"query": "linkedin post"}, 600),
    ]
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(lambda j: pages(j[1], j[2], j[4], **j[3]), jobs))
    out = {"ko": {}, "en": {}, "ko_answer": {}}
    for (lang, _, dataset, _, _), rows in zip(jobs, results):
        for row in rows:
            for model, prompt, answer in chat_rows(row, dataset):
                text = prose(answer)
                if not text:
                    continue
                ratio = hangul_ratio(text)
                bucket, style = lang, "linkedin" if LINKEDIN.search(prompt[:600]) else "writing"
                if lang == "ko":
                    if ratio <= 0.6:
                        continue
                    if not WRITING_KO.search(prompt[:600]) or prompt.strip().endswith("?"):
                        # 글쓰기 요청이 아니면 목록·제목이 전혀 없는 산문만 보충 자료로 둔다
                        if re.search(r"^\s*([-*•#]|\d+[.)])", text, re.M):
                            continue
                        bucket, style = "ko_answer", "answer"
                if lang == "en" and not (ratio < 0.05 and row.get("language") in ("English", "en")
                                         and LINKEDIN.search(prompt[:600]) and POST_REQUEST.search(prompt[:600])):
                    continue
                key = hashlib.sha1(text.encode()).hexdigest()[:16]
                out[bucket].setdefault(key, {
                    "id": f"chat-{key}", "label": "ai", "source": dataset, "generator": model,
                    "family": family(model), "lang": lang, "style": style,
                    "prompt": prompt[:1000], "text": text,
                })
    return [list(out[k].values()) for k in ("ko", "ko_answer", "en")]


def collect_eloquend():
    rows = csv.DictReader(io.StringIO(get(ELOQUEND).decode("utf-8")))
    return [{
        "id": f"eloquend-{i}", "label": "ai", "source": "eloquend", "generator": r["model"],
        "family": r["tool"].split()[0].lower(), "lang": "en", "style": "linkedin",
        "prompt": r["note"], "text": strip_chat(r["post"]),
    } for i, r in enumerate(rows) if r["tool"].startswith(("ChatGPT", "Gemini"))]


def collect_humans():
    csv.field_size_limit(10**9)
    with zipfile.ZipFile(io.BytesIO(get(KAGGLE))) as z:
        rows = list(csv.DictReader(io.StringIO(z.read("influencers_data.csv").decode("utf-8"))))
    seen, per_author, out = set(), Counter(), []
    # 해시 순서로 골라 특정 시기 글에 몰리지 않게 한다 (실행할 때마다 같은 결과)
    rows.sort(key=lambda r: hashlib.sha1((r["name"] + r["content"]).encode()).hexdigest())
    for r in rows:
        text = re.sub(r"\s*…\s*see more\s*$", "", r["content"]).strip()
        letters = re.findall(r"[^\W\d_]", text)
        english = letters and sum(c.isascii() for c in letters) / len(letters) > 0.97
        stop = len(re.findall(r"\b(the|and|to|of|is|in|for)\b", text, re.I))
        if not english or stop < 8 or not MIN_CHARS <= len(text) <= MAX_CHARS:
            continue
        key = hashlib.sha1(text[:200].encode()).hexdigest()[:16]
        if key in seen or per_author[r["name"]] >= HUMAN_PER_AUTHOR:
            continue
        seen.add(key)
        per_author[r["name"]] += 1
        out.append({
            "id": f"li-{key}", "label": "human", "source": "kaggle-linkedin-influencers", "lang": "en",
            "author": r["name"], "posted_before": "2021-09-06", "age_when_scraped": r["time_spent"], "text": text,
        })
    return out


def save(name, rows):
    path = RAW / name
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{path.relative_to(ROOT)}: {len(rows)}개", dict(Counter(r.get("family", r["label"]) for r in rows)))


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    save("linkedin_human_en.jsonl", collect_humans())
    ko, ko_answer, en = collect_chats()
    save("ai_chatgpt_gemini_en.jsonl", collect_eloquend() + en)
    save("ai_chatgpt_gemini_ko.jsonl", ko)
    save("ai_chatgpt_gemini_ko_answers.jsonl", ko_answer)


if __name__ == "__main__":
    main()
