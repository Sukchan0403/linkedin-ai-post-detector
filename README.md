# 🤖 AI Post Detector for LinkedIn

LinkedIn 피드의 글마다 **AI 문체 점수와 그 근거**를 붙여주는 크롬 확장입니다.

> "AI가 썼다"고 단정하지 않습니다. AI 글에 흔한 문체 패턴을 찾아 점수와 이유를 보여주고, 판단은 사용자가 합니다.

## 기능

- 피드 글 위에 `🤖 72% · AI 문체 강함` 같은 배지를 표시합니다.
- 배지를 누르면 판단 근거가 보입니다. 예: 상투적 표현, "X가 아니라 Y다" 구조, 이모지 목록, 댓글 유도 질문 등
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
src/model.js           학습 모델 점수 계산기 (아직 확장에 연결 안 함)
src/content.js         LinkedIn 피드에 배지를 붙이는 스크립트
src/content.css        배지 스타일
popup/                 통계 팝업
playground/            글 붙여넣기 테스트 페이지
tests/                 엔진 테스트 (npm test)
scripts/               데이터 수집·학습·평가 (아래 "학습 모델" 참고)
```

## 판별 방식

각 규칙이 점수(+는 AI 신호, -는 사람 신호)를 내고, 그 합을 로지스틱 함수로 0~100 사이 값으로 바꿉니다.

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

규칙 엔진과 별개로 글자 n-gram + 로지스틱 회귀 모델을 학습하고 있습니다. 아직 확장에는 연결하지 않았습니다.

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

현재 한계: 개발 주제 글로만 학습해서, 영화 감상문·수필처럼 주제가 다른 AI 글은 10% 안팎만 잡습니다.
실제 한국어 LinkedIn 사람 글로 오탐 확인을 하기 전까지는 확장에 넣지 않습니다.

## 한계

- 규칙 기반이라 AI 글을 사람이 다듬었거나, 원래 이런 문체로 쓰는 사람의 글은 틀리게 나올 수 있습니다.
- 점수는 "AI 글에 흔한 문체와 얼마나 비슷한가"를 뜻하며, AI가 썼다는 증거가 아닙니다.

## 로드맵

- [ ] 피드백 데이터로 규칙 가중치 조정
- [ ] (선택) LLM 판정 추가 — 사용자 API 키 사용
- [ ] (선택) 통계 기반 판별 (perplexity / Binoculars)
- [ ] 아이콘, 크롬 웹스토어 배포
