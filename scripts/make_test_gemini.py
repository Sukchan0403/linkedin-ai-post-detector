#!/usr/bin/env python3
"""
시험용 Gemini 한국어 링크드인 글을 만든다 → data/external/gemini_posts.jsonl (gitignore)

    python3 scripts/make_test_gemini.py --probe    # 모델마다 1번씩 불러 쓸 수 있는지만 확인
    python3 scripts/make_test_gemini.py            # 주제 25 × 요청 방식 4 = 100개. 끊기면 다시 실행해 이어서

- 시험에만 쓴다. 학습에 넣으면 탐지율을 믿을 수 없게 된다.
- 주제와 메모는 이 시험을 위해 새로 지었다. 학습 데이터(벨로그 개발 글)와 겹치지 않게 직무를 넓혔다.
- 주제마다 네 방식을 모두 쓰고 모델을 돌려 배정해, 방식별·모델별로 나눠 볼 수 있다.
- 키는 ~/.gemini_key 에서 읽고, 출력하거나 저장하지 않는다.
"""
import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "external" / "gemini_posts.jsonl"
API = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
CANDIDATES = ["gemini-4-argon", "gemini-4-carbon", "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-helium",
              "gemini-pro-latest", "gemini-flash-latest", "gemini-3.8-flash", "gemini-3.5-flash"]
WORKERS = 4
SYSTEM = "사용자가 요청한 글 본문만 출력한다. 머리말, 설명, 여러 가지 안 없이 완성된 글 하나만."

# (주제, 사람이 대충 적은 메모)
TOPICS = [
    ("신입 마케터로 첫 캠페인을 망친 경험", "광고비 300 썼는데 문의 4건. 타겟을 너무 넓게 잡음. 팀장이 혼 안내고 데이터 같이 봐줌. 두번째는 좀 나았음"),
    ("이직 후 3개월 회고", "연봉보고 옮겼는데 처음 한달은 후회. 용어도 모르겠고 물어볼 사람도 없었음. 지금은 적응함. 온보딩 문서 내가 만들고있음"),
    ("인사 담당자가 본 면접에서 아쉬운 지원자", "올해 면접 80명쯤 봄. 준비한 답만 외워서 말하는 분들 많음. 모르면 모른다고 하는 사람이 오히려 기억남"),
    ("카페 창업 1년을 접으며", "월세가 제일 컸음. 단골은 생겼는데 남는게 없었음. 그래도 후회는 안함. 다시 회사 다님"),
    ("영업 첫 계약을 따낸 날", "7번 거절당함. 8번째 갔을때 사장님이 커피 주심. 제품 얘기보다 그집 고민 들어준게 컸던듯"),
    ("디자이너가 개발자와 싸우지 않는 법", "여백 8px 가지고 싸운적 있음. 이유를 같이 적어 넘기니까 덜 싸움. 요즘은 초반부터 같이 봄"),
    ("간호사에서 의료 IT 기획자로 전직", "5년 병동. 교대근무로 몸 망가짐. 차트 프로그램 불편했던게 계기. 현장 아는게 무기가 됨"),
    ("대학생 공모전 수상 소감", "팀원 4명 밤샘. 중간에 한명 나감. 장려상인데 엄청 기뻤음. 발표때 손 떨었음"),
    ("팀장이 되고 가장 어려웠던 것", "내가 하면 빠른데 맡겨야함. 피드백 주는게 제일 어려움. 1on1을 매주 30분 잡음"),
    ("재택근무 2년 후기", "처음엔 좋았는데 외로움. 점심 혼자먹음. 출근 주2회로 바꾸니 나았음"),
    ("물류센터 현장 개선 사례", "피킹 동선 바꿔서 하루 40분 줄임. 아이디어는 현장 여사님이 냄. 사무실에선 안보이는게 있음"),
    ("육아휴직 복직 첫 주", "1년만에 복귀. 메신저부터 바뀜. 어린이집 전화올까 계속 폰봄. 동료들이 많이 도와줌"),
    ("스타트업에서 해고된 뒤 배운 점", "투자 안들어와서 절반 나감. 두달 쉼. 이력서 30군데. 회사랑 나를 분리해야한다는걸 배움"),
    ("데이터 분석가가 말하는 엑셀의 힘", "파이썬 배웠는데 현업은 엑셀 봄. 피벗 하나로 대표가 결정함. 도구보다 질문이 중요"),
    ("고객 불만 전화에서 배운 것", "CS 2년차. 30분 욕 들음. 끝까지 들으니 사과하심. 그 뒤로 환불 안내문을 바꿈"),
    ("ChatGPT를 업무에 써본 솔직한 후기", "회의록 정리는 좋음. 숫자는 자꾸 틀림. 보고서 초안에만 씀. 검토시간이 더 걸릴때도 있음"),
    ("중소기업 제조업 ESG 담당자의 하루", "혼자 담당. 원청에서 자료 요구 많음. 전기 사용량 엑셀로 모음. 공장장님 설득이 반"),
    ("비전공자 부트캠프 수료 후 취업 준비", "6개월 과정 끝. 서류 50개 넣고 3개 붙음. 자신감 떨어짐. 스터디가 버팀목"),
    ("좋은 회의와 나쁜 회의", "한시간 회의에 8명. 결정은 없음. 안건 없으면 안열기로 함. 회의가 반으로 줄음"),
    ("첫 해외 출장에서 느낀 점", "베트남 공장. 영어 못해서 번역기 씀. 같이 밥먹으니 친해짐. 메일로 2주 걸릴게 하루에 끝남"),
    ("번아웃을 겪고 일하는 방식을 바꾼 이야기", "작년 가을에 출근하다 지하철에서 내림. 상담 받음. 저녁 7시 이후 알림 끔. 일은 안망함"),
    ("채용 공고를 다시 쓴 이유", "지원자가 2명이었음. 우대사항 12개를 3개로 줄임. 연봉 범위 적음. 지원자 40명 옴"),
    ("멘토링을 하면서 오히려 배운 것", "대학생 멘티 3명. 질문에 답 못한적 많음. 내가 왜 이일 하는지 다시 생각하게됨"),
    ("건설 현장 안전관리자의 이야기", "잔소리꾼 소리 들음. 안전모 안쓰는분이 제일 힘듦. 작년 사고 0건. 제일 뿌듯"),
    ("퇴사하는 동료를 보내며", "4년 같이 일함. 내 첫 사수. 혼날때 옆에 있어줌. 마지막날 밥먹고 울컥"),
]

MODES = {
    "plain": lambda t, m: f"{t}에 대해 링크드인에 올릴 글 써줘",
    "human": lambda t, m: f"링크드인에 올릴 글 써줘. 주제는 {t}. AI가 쓴 티 안 나게 진짜 사람이 쓴 것처럼 자연스럽게 써줘.",
    "polish": lambda t, m: f"내가 대충 쓴 메모인데 링크드인에 올릴 글로 다듬어줘.\n\n{m}",
    "casual": lambda t, m: f"{t} 얘기로 링크드인 글 하나 써줘. 너무 딱딱하지 않게, 이모지랑 해시태그는 빼고 300~500자 정도로.",
}


def call(key, model, prompt, tries=5):
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    err = ""
    for attempt in range(tries):
        req = urllib.request.Request(API.format(model), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.load(r)
            c = (d.get("candidates") or [{}])[0]
            if c.get("finishReason") != "STOP":
                return None, f"finishReason {c.get('finishReason')}"
            text = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought"))
            return text.strip(), d.get("modelVersion", model)
        except urllib.error.HTTPError as e:
            err = f"{e.code} " + e.read().decode(errors="replace").replace(key, "<key>").replace("\n", " ")[:260]
            if e.code not in (429, 500, 503):
                break
        except OSError as e:
            err = str(e)
        if attempt < tries - 1:
            time.sleep(4 * 2**attempt)
    return None, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--models", default="", help="쉼표로 구분. 돌려가며 배정한다")
    args = ap.parse_args()
    key = (Path.home() / ".gemini_key").read_text().strip()

    if args.probe:
        with ThreadPoolExecutor(WORKERS) as ex:
            for m, (text, info) in zip(CANDIDATES, ex.map(lambda m: call(key, m, MODES["plain"](*TOPICS[0]), tries=1), CANDIDATES)):
                print(f"{'✔' if text else '✖'} {m}: {info}" + (f" · {len(text)}자 · {text[:60]!r}" if text else ""))
        return

    models = [m for m in args.models.split(",") if m]
    if not models:
        sys.exit("--models 를 지정하세요 (--probe 로 확인)")
    rows = [json.loads(l) for l in OUT.read_text().split("\n") if l.strip()] if OUT.exists() else []
    done = {r["id"] for r in rows}
    jobs = []
    for i, (topic, memo) in enumerate(TOPICS):
        for j, mode in enumerate(MODES):
            model = models[(i + j) % len(models)]
            job_id = f"{model}-{i:02d}-{mode}"  # 모델 묶음별로 따로 실행해도 겹치지 않는다
            if job_id not in done:
                jobs.append((job_id, topic, mode, MODES[mode](topic, memo), model))
    lock, failed = threading.Lock(), Counter()

    def run(job):
        job_id, topic, mode, prompt, model = job
        text, info = call(key, model, prompt)
        with lock:
            if not text:
                failed[f"{model}: {info[:160]}"] += 1
                return
            with OUT.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": job_id, "label": "ai", "source": "gemini-api", "generator": info, "requested": model,
                                    "family": "gemini", "lang": "ko", "topic": topic, "style": mode, "prompt": prompt,
                                    "text": text}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(run, jobs))
    print(f"새로 {len(jobs) - sum(failed.values())}개 · 실패 {sum(failed.values())}개 · 전체 {len(done) + len(jobs) - sum(failed.values())}개")
    for k, n in failed.most_common():
        print(f"  {n}× {k}")


if __name__ == "__main__":
    main()
