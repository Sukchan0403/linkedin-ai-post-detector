#!/usr/bin/env python3
"""
벨로그에서 "사람이 쓴 글" 평가 데이터를 모은다.

- ChatGPT 공개(2022-11-30) 이전에 발행된 글만 사람 글로 본다.
- 회고/후기/취업처럼 경험과 의견을 쓰는 키워드로 검색한다.
- 본문은 벨로그가 llms.txt 에서 안내하는 공개 Markdown 주소(/@user/slug.md)로 받는다.
- 원문은 작성자에게 저작권이 있으므로 data/ (gitignore) 에만 저장하고 재배포하지 않는다.

사용법:
    python3 scripts/collect_velog.py --target 260
    # 학습용: 평가 세트 작성자 제외
    python3 scripts/collect_velog.py --target 1200 --pages 20 --extra-keywords \
        --out data/raw/train_human.jsonl --exclude data/raw/velog_human.jsonl
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

GRAPHQL = "https://v3.velog.io/graphql"
USER_AGENT = "ai-text-eval-dataset-bot/0.1 (non-commercial research; low rate)"
CUTOFF = "2022-11-30"  # 이 날짜 이전 글만 사람 글로 사용
DELAY = 1.2  # 요청 간격(초)
MAX_PER_AUTHOR = 2
MIN_CHARS, MAX_CHARS = 300, 1500

KEYWORDS = [
    "회고", "후기", "취업 후기", "신입 개발자", "이직", "면접 후기", "퇴사",
    "부트캠프", "1년 회고", "커리어", "사이드 프로젝트 후기", "개발자 생각",
    "주니어 개발자", "인턴 후기", "스터디 후기", "취준", "비전공", "번아웃",
]

# 학습용 대량 수집 때 추가로 쓰는 키워드
EXTRA_KEYWORDS = [
    "2021 회고", "2020 회고", "2022 상반기 회고", "분기 회고", "한 달 회고", "주간 회고",
    "프로젝트 회고", "팀 프로젝트", "해커톤", "코딩테스트 후기", "합격 후기", "불합격",
    "이력서", "포트폴리오", "멘토링", "커뮤니케이션", "코드 리뷰", "성장", "공부법",
    "개발 공부", "독서", "컨퍼런스 후기", "우아한테크코스", "부스트캠프", "SSAFY",
    "42서울", "국비지원", "전직", "프리랜서", "스타트업", "첫 출근", "온보딩",
    "1년차", "2년차", "3년차", "퇴사 후기", "이직 후기", "연봉", "사이드 프로젝트",
    "오픈소스 기여", "블로그를 시작하며", "개발자로 살아남기", "생각 정리", "고민",
]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "raw" / "velog_human.jsonl"

SEARCH_QUERY = """
query($i: GetSearchPostsInput!) {
  searchPosts(input: $i) {
    posts { id title released_at url_slug tags user { username } }
  }
}"""


def http(url, data=None, accept=None):
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, data=data, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            print(f"  재시도 ({e})", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
        finally:
            time.sleep(DELAY)


def search(keyword, offset):
    body = http(GRAPHQL, {"query": SEARCH_QUERY, "variables": {"i": {"keyword": keyword, "limit": 20, "offset": offset}}})
    return json.loads(body)["data"]["searchPosts"]["posts"]


def fetch_markdown(username, slug):
    url = f"https://velog.io/@{urllib.parse.quote(username)}/{urllib.parse.quote(slug)}.md"
    return url.removesuffix(".md"), http(url, accept="text/markdown")


def clean_markdown(md):
    """Markdown 을 링크드인 글처럼 산문만 남긴 텍스트로 바꾼다."""
    md = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.S)  # frontmatter
    md = re.sub(r"```.*?```", "\n", md, flags=re.S)  # 코드 블록
    md = re.sub(r"~~~.*?~~~", "\n", md, flags=re.S)
    md = re.sub(r"<[^>]+>", "", md)  # HTML
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)  # 이미지
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)  # 링크 → 텍스트
    md = re.sub(r"`([^`]*)`", r"\1", md)  # 인라인 코드
    md = re.sub(r"https?://\S+", "", md)

    paras = []
    for block in re.split(r"\n\s*\n", md):
        lines = []
        for line in block.split("\n"):
            s = line.strip()
            if not s or s.startswith("|") or re.fullmatch(r"[-*_=]{3,}", s):
                continue  # 표, 구분선
            s = re.sub(r"^#{1,6}\s*", "", s)  # 제목 기호
            s = re.sub(r"^>\s?", "", s)  # 인용
            s = re.sub(r"(\*\*|__)(.*?)\1", r"\2", s)  # 굵게
            lines.append(s)
        if lines:
            paras.append("\n".join(lines))
    return paras


def hangul_ratio(text):
    letters = re.findall(r"[^\W\d_]", text)
    if not letters:
        return 0
    return len(re.findall(r"[가-힣]", text)) / len(letters)


def excerpt(paras):
    """앞에서부터 문단을 이어 붙여 MIN~MAX 길이의 발췌를 만든다. 한글 산문이 아닌 문단은 건너뛴다."""
    out, size = [], 0
    for p in paras:
        if hangul_ratio(p) < 0.5 or len(p) < 20:
            continue
        if size + len(p) > MAX_CHARS:
            if size >= MIN_CHARS:
                break
            p = p[: MAX_CHARS - size]
            # 문장 중간에서 끊기지 않게 마지막 문장 끝까지만 남긴다
            ends = [m.end() for m in re.finditer(r"[.!?。…]+[\"')\]]?(?=\s|$)|다(?=\s|$)", p)]
            if ends:
                p = p[: ends[-1]]
        out.append(p)
        size += len(p) + 2
        if size >= MAX_CHARS:
            break
    text = "\n\n".join(out).strip()
    return text if len(text) >= MIN_CHARS else None


def load_existing(path):
    if not path.exists():
        return {}
    rows = {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        rows[r["id"]] = r
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=260, help="모을 글 수")
    ap.add_argument("--pages", type=int, default=10, help="키워드당 검색 페이지 수(페이지당 20개)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--exclude", type=Path, nargs="*", default=[],
                    help="이 JSONL 들에 있는 글과 작성자는 건너뛴다 (평가 세트와 겹치지 않게)")
    ap.add_argument("--extra-keywords", action="store_true", help="학습용 추가 키워드까지 사용")
    args = ap.parse_args()

    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = load_existing(out)
    per_author = {}
    for r in rows.values():
        per_author[r["author"]] = per_author.get(r["author"], 0) + 1
    seen = set(rows)

    banned_authors = set()
    for path in args.exclude:
        for r in load_existing(path).values():
            seen.add(r["id"])
            banned_authors.add(r["author"])
    print(f"기존 {len(rows)}개에서 이어서 수집, 목표 {args.target}개, 제외 작성자 {len(banned_authors)}명")

    keywords = KEYWORDS + (EXTRA_KEYWORDS if args.extra_keywords else [])
    with out.open("a") as f:
        for kw in keywords:
            for page in range(args.pages):
                if len(rows) >= args.target:
                    print(f"목표 달성: {len(rows)}개 → {out}")
                    return
                try:
                    posts = search(kw, page * 20)
                except Exception as e:  # noqa: BLE001
                    print(f"[{kw}] 검색 실패: {e}", file=sys.stderr)
                    break
                if not posts:
                    break
                for p in posts:
                    if p["id"] in seen:
                        continue
                    seen.add(p["id"])
                    author = p["user"]["username"]
                    if (
                        p["released_at"][:10] >= CUTOFF
                        or author in banned_authors
                        or per_author.get(author, 0) >= MAX_PER_AUTHOR
                    ):
                        continue
                    try:
                        url, md = fetch_markdown(author, p["url_slug"])
                    except Exception as e:  # noqa: BLE001
                        print(f"  본문 실패 {author}/{p['url_slug']}: {e}", file=sys.stderr)
                        continue
                    text = excerpt(clean_markdown(md))
                    if not text:
                        continue
                    row = {
                        "id": p["id"],
                        "source": "velog",
                        "label": "human",
                        "url": url,
                        "author": author,
                        "title": p["title"],
                        "tags": p["tags"],
                        "released_at": p["released_at"],
                        "keyword": kw,
                        "text": text,
                    }
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    rows[p["id"]] = row
                    per_author[author] = per_author.get(author, 0) + 1
                    print(f"[{len(rows):3d}] {p['released_at'][:10]} {author}: {p['title'][:40]}")
                    if len(rows) >= args.target:
                        break
    print(f"키워드 소진: {len(rows)}개 → {out}")


if __name__ == "__main__":
    main()
