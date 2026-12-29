#!/usr/bin/env python3
"""
학습용 Gemini 한국어 링크드인 글을 만든다 → data/raw/train_ai_gemini.jsonl (gitignore)

    python3 scripts/make_train_gemini.py --models gemini-3.5-flash-lite,gemini-3.1-flash-lite
    # 끊기면 같은 명령으로 다시 실행하면 이어서 만든다

- 시험용(make_test_gemini.py → data/external/gemini_posts.jsonl)과 주제를 겹치지 않게 새로 지었다.
  시험용 주제와 겹치면 시험 결과를 믿을 수 없다. TEST_TOPIC_WORDS 로 한 번 더 확인한다.
- 요청 방식 4가지(그냥 / AI 티 안 나게 / 메모 다듬기 / 짧고 편하게)는 시험용과 같다.
  실제 사용자가 요청하는 방식이 이 정도라서다.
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
OUT = ROOT / "data" / "raw" / "train_ai_gemini.jsonl"
TEST = ROOT / "data" / "external" / "gemini_posts.jsonl"
API = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
WORKERS = 3
SYSTEM = "사용자가 요청한 글 본문만 출력한다. 머리말, 설명, 여러 가지 안 없이 완성된 글 하나만."

# (주제, 사람이 대충 적은 메모). 시험용 25개 주제(마케터 첫 캠페인, 이직 3개월, 카페 창업 …)와 다른 직무·상황
TOPICS = [
    ("회계팀 신입의 첫 결산", "1월 결산 처음. 숫자 하나 안맞아서 새벽까지. 원인은 환율 적용일. 선배가 체크리스트 줌"),
    ("교사에서 에듀테크 회사로 이직", "초등교사 7년. 수업 도구 불편해서 직접 만들다 이직. 현장 감각이 강점이자 약점"),
    ("프리랜서 번역가 3년차의 수입 이야기", "첫해 월 80. 지금은 안정적. 단가 협상 못해서 손해 많이 봄. 전문분야 하나 정함"),
    ("사내 동호회를 만든 이유", "등산 동호회 만듦. 처음 3명. 지금 20명. 다른 팀 사람 알게되니 협업이 쉬워짐"),
    ("편의점 점장으로 일하며 배운 고객 응대", "야간 알바 구하기 힘듦. 단골 할머니가 매일 오심. 작은 인사가 매출보다 중요하더라"),
    ("첫 사내 발표를 망친 날", "슬라이드 40장. 시간 초과. 질문에 답 못함. 다음엔 10장으로 줄여서 다시 함"),
    ("병원 행정직의 야근 줄이기", "보험 청구 수작업. 매크로 하나 만들어서 하루 1시간 줄임. 팀장님이 다른 팀에도 공유"),
    ("군 전역 후 첫 취업", "전역하고 6개월 공백. 면접에서 공백 질문 많이 받음. 군에서 했던 물자관리 경험을 살림"),
    ("UX 리서처가 사용자 인터뷰에서 놀란 순간", "어르신 사용자 인터뷰. 버튼을 못찾으심. 우리가 당연하다 생각한게 아니었음"),
    ("소상공인 온라인 판매 시작기", "반찬가게. 스마트스토어 시작. 사진 찍는게 제일 어려움. 첫 리뷰에 울컥"),
    ("공무원에서 민간 기업으로", "9급 6년. 안정적이었지만 답답. 연봉은 비슷. 속도가 너무 달라서 처음 힘들었음"),
    ("콜센터 상담원의 감정노동", "하루 120콜. 욕설 전화 녹음 안내 생기고 좀 나아짐. 동료끼리 커피타임이 버팀목"),
    ("연구원이 논문 리젝을 받고", "3번째 리젝. 리뷰어 코멘트 보고 하루 멍함. 실험 하나 추가해서 다시 냄. 결국 붙음"),
    ("영상 편집자로 독립한 첫해", "유튜버 3명 고정 거래처. 마감이 몰리면 잠 못잠. 계약서 없이 일하다 돈 떼임"),
    ("사회복지사가 말하는 현장의 현실", "담당 가구 60. 서류가 반. 그래도 어르신이 고맙다고 할때 버팀. 인력이 너무 부족"),
    ("주니어 PM이 일정 지연을 보고한 날", "2주 지연. 말하기 무서웠음. 미리 말하니 오히려 대표가 고맙다고. 숨기는게 제일 나쁨"),
    ("호텔리어의 새벽 근무", "프런트 나이트. 외국인 손님 컴플레인. 객실 업그레이드로 해결. 다음날 손편지 받음"),
    ("50대에 처음 배운 코딩", "회사 그만두고 파이썬 배움. 아들한테 물어봄. 엑셀 자동화 하나 만듦. 늦은건 없더라"),
    ("농업 스타트업 현장 이야기", "딸기 농가 센서 설치. 농민분들 처음엔 안믿음. 같이 밭에서 일하고 나서 신뢰 생김"),
    ("보안 담당자가 겪은 피싱 훈련", "모의 피싱 메일 보냄. 30퍼센트 클릭. 혼내지 않고 교육으로. 두번째엔 8퍼센트"),
    ("항공 승무원에서 HR로 전환", "승무원 8년. 코로나로 휴직. 교육 담당 경험 살려 HR로. 사람 상대하는건 똑같음"),
    ("외국계 회사에서 영어로 일하기", "처음엔 한마디도 못함. 미팅 전에 할말 3개 적어감. 1년 지나니 농담도 함"),
    ("작은 출판사 편집자의 하루", "원고 5개 동시 진행. 작가 마감 독촉이 일. 책 나오는 날이 제일 좋음"),
    ("물리치료사가 본 직장인 거북목", "환자 절반이 사무직. 모니터 높이만 바꿔도 좋아짐. 스트레칭 영상 만들어 공유"),
    ("이커머스 MD의 시즌 준비", "블프 준비 3개월. 재고 예측 실패해서 품절. 다음해엔 데이터팀이랑 같이 함"),
    ("엔지니어가 영업 지원을 하며 배운 것", "기술만 알면 된다 생각. 고객은 기술 말고 문제 해결을 원함. 설명 방식을 바꿈"),
    ("사내 강사로 처음 강의한 경험", "신입 대상 엑셀 강의. 너무 빨리 진행. 실습 위주로 바꾸니 만족도 올라감"),
    ("푸드트럭 운영 2년 후기", "축제 위주. 비오면 공침. 단골 회사 점심 납품으로 안정. 체력이 제일 중요"),
    ("법무팀 신입이 계약서 검토하며", "조항 하나 놓쳐서 선배가 잡아줌. 그 뒤로 체크리스트. 꼼꼼함보다 질문이 중요"),
    ("게임 QA에서 기획자로", "버그 리포트 3년. 기획서 빈틈이 보이기 시작. 사내 공모로 기획팀 이동"),
    ("반도체 공장 교대근무 이야기", "4조 3교대. 생활리듬 엉망. 클린룸 방진복 적응. 동기들이 가족 같음"),
    ("스타트업 첫 투자 유치 과정", "VC 30곳 미팅. 거절 이유 정리하니 사업계획 바뀜. 31번째에 시드 받음"),
    ("도서관 사서가 본 요즘 이용자", "책보다 공부하러 옴. 프로그램 기획으로 어린이 이용자 늘림. 조용한 공간 수요 큼"),
    ("디지털 마케팅 대행사 야근 문화", "클라이언트 요청 밤 10시. 거절 못함. 대표가 바뀌고 9시 이후 연락 금지"),
    ("환경 엔지니어의 현장 점검", "폐수 처리장 점검. 냄새 적응 안됨. 수치 기준 넘으면 바로 보고. 책임감 무거움"),
    ("인턴이 정규직 전환에 실패하고", "6개월 인턴. 전환 안됨. 이유 물어봤더니 주도성. 다음 회사에선 먼저 제안함"),
    ("고객 데이터로 이탈을 줄인 경험", "구독 해지 많음. 해지 사유 설문 분석. 결제일 알림 하나 추가해서 이탈 줄임"),
    ("사내 커뮤니케이션 담당자의 고민", "사내 뉴스레터 오픈율 15퍼. 짧게 바꾸고 직원 인터뷰 넣으니 40퍼"),
    ("워킹맘의 승진 이야기", "승진 대상자 됐는데 고민. 남편이랑 육아 분담 다시 정함. 팀원들이 응원해줌"),
    ("은퇴를 앞둔 선배에게 들은 말", "35년 근무. 마지막 회식. 사람이 남는다고 하심. 일보다 관계를 챙기라고"),
]
TEST_TOPIC_WORDS = ["마케터", "이직 후", "인사 담당자", "카페 창업", "첫 계약", "디자이너", "간호사", "공모전",
                    "팀장이 되고", "재택근무", "물류센터", "육아휴직", "해고", "엑셀의 힘", "고객 불만", "ChatGPT",
                    "ESG", "부트캠프", "회의", "해외 출장", "번아웃", "채용 공고", "멘토링", "안전관리자", "퇴사하는 동료"]

MODES = {
    "plain": lambda t, m: f"{t}에 대해 링크드인에 올릴 글 써줘",
    "human": lambda t, m: f"링크드인에 올릴 글 써줘. 주제는 {t}. AI가 쓴 티 안 나게 진짜 사람이 쓴 것처럼 자연스럽게 써줘.",
    "polish": lambda t, m: f"내가 대충 쓴 메모인데 링크드인에 올릴 글로 다듬어줘.\n\n{m}",
    "casual": lambda t, m: f"{t} 얘기로 링크드인 글 하나 써줘. 너무 딱딱하지 않게, 이모지랑 해시태그는 빼고 300~500자 정도로.",
}


def call(key, model, prompt, tries=6):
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
            err = f"{e.code} " + e.read().decode(errors="replace").replace(key, "<key>").replace("\n", " ")[:200]
            if e.code not in (429, 500, 503):
                break
        except OSError as e:
            err = str(e)
        if attempt < tries - 1:
            time.sleep(5 * 2**attempt)
    return None, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="쉼표로 구분. 주제·방식마다 돌려가며 배정")
    args = ap.parse_args()
    overlap = [t for t, _ in TOPICS if any(w in t for w in TEST_TOPIC_WORDS)]
    if overlap:
        sys.exit(f"시험용 주제와 겹침: {overlap}")
    if TEST.exists():
        test_topics = {json.loads(l)["topic"] for l in TEST.read_text().split("\n") if l.strip()}
        assert not test_topics & {t for t, _ in TOPICS}, "시험용 주제와 같은 주제가 있습니다"

    key = (Path.home() / ".gemini_key").read_text().strip()
    models = args.models.split(",")
    rows = [json.loads(l) for l in OUT.read_text().split("\n") if l.strip()] if OUT.exists() else []
    done = {r["id"] for r in rows}
    jobs = []
    for i, (topic, memo) in enumerate(TOPICS):
        for j, mode in enumerate(MODES):
            job_id = f"train-{i:02d}-{mode}"
            if job_id not in done:
                jobs.append((job_id, topic, mode, MODES[mode](topic, memo), models[(i + j) % len(models)]))
    lock, failed = threading.Lock(), Counter()

    def run(job):
        job_id, topic, mode, prompt, model = job
        text, info = call(key, model, prompt)
        with lock:
            if not text:
                failed[f"{model}: {info[:120]}"] += 1
                return
            with OUT.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": job_id, "label": "ai", "source": "gemini-api", "generator": info,
                                    "requested": model, "family": "gemini", "topic": topic, "style": mode,
                                    "prompt": prompt, "text": text}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(run, jobs))
    print(f"새로 {len(jobs) - sum(failed.values())}개 · 실패 {sum(failed.values())}개 · 전체 {len(done) + len(jobs) - sum(failed.values())}개")
    for k, n in failed.most_common():
        print(f"  {n}× {k}")


if __name__ == "__main__":
    main()
