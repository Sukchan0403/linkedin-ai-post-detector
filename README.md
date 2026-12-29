# 🤖 AI Post Detector for LinkedIn

LinkedIn 피드의 글마다 **AI 문체가 의심되는지와 참고할 특징**을 붙여주는 크롬 확장입니다.

> "AI가 썼다"고 단정하지 않습니다. AI 글과 문체가 비슷한지 보여주고, 판단은 사용자가 합니다.

## 기능

- 피드 글 위에 `🤖 AI 문체 의심` 또는 `🤖 뚜렷한 흔적 없음` 배지를 표시합니다.
- 배지를 누르면 모델 점수를 가장 많이 올린 문장과 참고할 문체 특징이 보입니다. 예: 상투적 표현, "X가 아니라 Y다" 구조, 이모지 목록, 댓글 유도 질문 등
- 사람 글의 신호(구어체, ㅋㅋ, 소문자 i 등)는 점수를 깎습니다.
- 영어와 한국어 글을 지원합니다.
- 팝업에서 "내 피드의 AI 글 비율" 통계를 볼 수 있습니다.
- 👍/👎 피드백을 저장하고 JSON으로 내보낼 수 있어서 규칙을 개선하는 데 씁니다.
- **읽기 전용입니다.** 좋아요, 댓글 같은 동작은 하지 않고 LinkedIn API도 호출하지 않습니다. 모든 데이터는 브라우저 안(`chrome.storage.local`)에만 저장됩니다.

## 설치 (개발 모드)

1. 크롬에서 `chrome://extensions`를 엽니다.
2. 오른쪽 위 **개발자 모드**를 켭니다.
3. **압축해제된 확장 프로그램을 로드합니다**를 누르고 이 폴더를 선택합니다.
4. LinkedIn 피드를 새로고침합니다.

## 플레이그라운드

`playground/index.html`을 브라우저로 열면 LinkedIn 없이 글을 붙여넣어 바로 테스트할 수 있습니다. 데모 영상을 찍을 때도 쓸 수 있습니다.

## 구조

```
manifest.json          크롬 확장 설정 (MV3)
src/detector.js        판별 엔진: 규칙 → 점수(0~100) + 근거
src/model.js           학습 모델 점수 계산기 (sklearn 과 같은 계산)
src/judge.js           최종 판단: 한국어는 모델, 그 외는 규칙
src/postdate.js        글 번호에서 올린 시각을 읽음 (옛날 글 오탐 세기)
src/background.js      모델 파일을 읽어 content.js 에 전달
src/content.js         LinkedIn 피드에 배지를 붙이는 스크립트
src/content.css        배지 스타일
popup/                 통계 팝업
playground/            글 붙여넣기 테스트 페이지
tests/                 엔진 테스트 (npm test)
scripts/               데이터 수집·학습·평가 (아래 "학습 모델" 참고)
```

## 판별 방식

한국어 글은 학습 모델(`models/wide.json`) 점수가 기준점(0.8 이상, 학습 때 정해 모델 파일에 저장)을 넘으면 "AI 문체 의심"으로 표시합니다. 모델 파일은 Git에 없으며, 없으면 규칙만 씁니다. 영어 글은 규칙 점수 65 이상일 때 의심으로 표시합니다. 모델은 150자보다 짧은 한국어 글을 판단하지 않습니다.

아래는 규칙 엔진의 점수로, 플레이그라운드에서 볼 수 있습니다. 각 규칙이 점수(+는 AI 신호, -는 사람 신호)를 내고, 그 합을 로지스틱 함수로 0~100 사이 값으로 바꿉니다.

| 점수 | 표시 |
|---|---|
| 65 이상 | AI 문체 강함 |
| 40 ~ 64 | 애매함 |
| 40 미만 | 사람 문체 |

이모지 목록이나 짧은 줄 같은 서식 신호만으로는 64점을 넘지 않습니다. 상투적 표현 같은 문장 신호가 함께 있어야 "AI 문체 강함"이 됩니다.

규칙을 추가하려면 `src/detector.js`의 `RULES` 배열에 `{ id, run(ctx) }`를 추가하면 됩니다. 문장 신호라면 `WORDING_RULES`에도 id를 넣습니다.

## LinkedIn 화면 구조가 바뀌면

LinkedIn은 DOM 구조를 자주 바꿉니다. 배지가 안 붙으면 `src/content.js` 맨 위의 `POST_SELECTORS`와 `TEXT_SELECTORS`를 개발자 도구에서 확인한 클래스명으로 고치면 됩니다.

## 테스트

```bash
npm test
```

## 학습 모델 (실험 중)

글자 n-gram + 로지스틱 회귀 모델입니다. `wide.json`을 개인 컴퓨터의 확장에서 시험하고 있습니다.

```bash
python3 -m venv .venv && .venv/bin/pip install scikit-learn numpy
.venv/bin/python scripts/train_baseline.py   # → models/baseline.json
npm run test:model                           # 오탐 테스트
```

- 학습 데이터: 벨로그 사람 글(2022-11 이전), Claude 생성 글, ChatGPT·Gemini 웹에서 직접 만든 글
  (`scripts/make_manual_prompts.py` → `scripts/import_manual.py`). 원문은 `data/`에만 두고 레포에 올리지 않습니다.
- 지름길 차단: 문장 끝 어미(존댓말/반말)와 해시태그는 점수 계산 전에 지웁니다. 직접 만든 글은 맨 위 제목 줄을 지우고 가져옵니다.
- 오탐 테스트(`scripts/check_model.py`): 사람 글 오탐률, 말투를 바꾼 글, 기호를 정리한 글, 브라우저 계산(`src/model.js`)과의 점수 일치,
  처음 보는 ChatGPT·Gemini 글 탐지율(개선 목표로 걸어 둔 알려진 실패)

현재 한계: `baseline.json`은 개발 주제 글로만 학습해서, 영화 감상문·수필처럼 주제가 다른 AI 글은 10% 안팎만 잡습니다.

`wide.json`은 학생 에세이, 네이버 블로그, ChatGPT·Gemini 일반 답변의 절반, 한국어 위키백과(설명하는 사람 글), 국민청원과 연설문(격식체 사람 글), 벨로그 사람 글 추가분을 더해 학습합니다.
짧은 조각과 말투를 바꾼 사본도 함께 넣습니다. 처음 보는 ChatGPT·Gemini 글을 82~98% 잡고, 학습에 안 쓴 사람 글 오탐은 0~1.1%입니다 (기준점 0.8).

| 시험 (학습에 안 쓴 글) | 결과 |
|---|---|
| Gemini API로 만든 링크드인 글 113개 (`make_test_gemini.py`) | 98.2% 탐지 |
| ChatGPT·Gemini 한국어 게시글 33개 | 81.8% 탐지 |
| ChatGPT·Gemini 일반 답변 523개 (학습에 안 쓴 절반) | 84.3% 탐지 |
| 벨로그 원문 길이 사람 글 200개 | 오탐 0.5% (1개) |
| 학습에서 뺀 벨로그 사람 글 170개 | 오탐 0.6% (1개) |
| 블로그·에세이·위키 사람 글 421개 | 오탐 0.5% (2개, 모두 블로그) |
| 2017~2019년 국민청원 글 2,438개 (`collect_petitions.py`) | 오탐 0.04% (1개) |
| 연설문 등 격식체 글 1,691개 (`collect_formal.py`) | 오탐 0% |

기준점은 학습용 사람 글 교차검증에서 오탐이 1%가 되는 값(지금 0.71)과 하한 `MIN_THRESHOLD`(0.8) 중 큰 값입니다.
교차검증 값은 학습 글과 같은 종류로만 잰 값이라 처음 보는 글에서는 오탐이 더 나와서, 하한을 둡니다.
사람 글을 잘못 찍는 쪽이 더 해로워서 0.8을 씁니다. 일반 답변 탐지율은 기준점을 내리지 않고 학습 글의 균형을 바꿔 73.2%에서 84.3%로 올렸습니다.
ChatGPT·Gemini 답변(`collect_answers_more.py`)과 사람 설명문·격식체 글을 함께 늘리고, AI 게시글을 3배로 반영했습니다. 그 대신 학습 글 교차검증 오탐은 0.37%에서 0.65%로 늘었습니다.

일반 답변은 요청 단위로 반을 나눠 학습에 안 쓴 쪽만 시험합니다. 다만 같은 데이터셋에서 나온 글이라, 전혀 다른 곳의 AI 글에서는 더 낮을 수 있습니다.
학습에 한 번도 안 나온 사용자의 답변만 따로 재면 92개 중 76개(82.6%)입니다.
Gemini API 글 중 100개는 학습에도 쓴 Flash-Lite 두 모델이 다른 주제로 쓴 글입니다. 학습에 안 쓴 모델의 글은 13개뿐입니다.

```bash
python3 scripts/collect_petitions.py                       # 국민청원 글 (학습용·시험용 따로)
.venv/bin/python scripts/collect_formal.py                 # 격식체 사람 글 (학습용·시험용 따로, pyarrow 필요)
python3 scripts/collect_wiki.py                            # 위키백과 글
(cd scripts && ../.venv/bin/python collect_answers_more.py) # ChatGPT·Gemini 답변 추가분 (collect_public.py 다음에)
.venv/bin/python scripts/train_wide.py                     # → models/wide.json
.venv/bin/python scripts/check_model.py models/wide.json
```

한국어 LinkedIn 글의 오탐률은 확장을 켠 채 2022년 11월 이전 글을 보면 팝업에 나옵니다. ChatGPT가 나오기 전 글이라 여기서 뜬 의심은 오탐으로 봅니다.

설문으로 받은 글이 있으면 확장과 같은 판단으로 오탐률·탐지율을 잽니다. 받은 글은 시험용으로만 쓰고 학습에 넣지 않습니다.

```bash
python3 scripts/check_survey.py 응답.csv
```

위키백과(CC BY-SA)는 `scripts/collect_wiki.py`로 받습니다. 에세이·블로그 데이터에는 이용 허가 조건이 적혀 있지 않아, 확인하기 전까지 원문과 `wide.json`은 배포하지 않습니다.
실제 한국어 LinkedIn 사람 글의 오탐률은 아직 재지 못했습니다.
이전 모델은 격식 있는 존댓말로 의견을 말하는 사람 글에 약해서, 연설문 등 격식체 글을 19% 나 의심했습니다. 같은 종류의 글을 학습에 넣어 0.1% 아래로 줄였습니다.
국민청원·연설문 시험 글은 학습에 쓴 글과 출처가 같으므로, 다른 곳의 격식체 글에서는 오탐이 더 많을 수 있습니다.

## 한계

- 규칙 기반이라 AI 글을 사람이 다듬었거나, 원래 이런 문체로 쓰는 사람의 글은 틀리게 나올 수 있습니다.
- 점수는 "AI 글에 흔한 문체와 얼마나 비슷한가"를 뜻하며, AI가 썼다는 증거가 아닙니다.

## 로드맵

- [ ] 피드백 데이터로 규칙 가중치 조정
- [ ] (선택) LLM 판정 추가 — 사용자 API 키 사용
- [ ] (선택) 통계 기반 판별 (perplexity / Binoculars)
- [ ] 아이콘, 크롬 웹스토어 배포
