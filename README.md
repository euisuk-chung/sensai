**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [English quickstart](docs/QUICKSTART.en.md)

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.png">
  <img src="docs/assets/hero.png" alt="SensAI" width="100%">
</picture>

# SensAI · 첫 질문부터 다음 공부까지 이어 주는 개인 AI 튜터

“분모가 다른 분수는 어떻게 비교해?” “시에서 화자의 마음을 어떤 표현으로 알 수 있을까?” **자유 질문**에 지금 배우고 싶은 내용을 적고 난이도를 골라 보세요. 개념마다 질문과 자료를 따로 보관해 수학은 기초부터, 문학은 근거를 찾는 심화 수업부터 시작할 수 있습니다.

**아주 쉽게 · 기초 · 심화 · 응용** 중에서 고르세요. 같은 주제에서는 마지막 수업의 수준이 이어집니다. 첫 수업 뒤 **문제 → 확인 문제 만들기**를 누르면 연습을 요청할 수 있습니다. 제출 전에 **틀리면 추가 연습**을 끄면 채점과 해설만 보고 마칠 수 있습니다.

![빈 학습 공간에서 주제와 난이도 고르기](docs/assets/choose-topic.jpg)

[데모 영상 2분 52초](https://youtu.be/ifQHVTqLlVA) · [오답 후 새 연습부터 보기](https://youtu.be/ifQHVTqLlVA?t=98) · [사용법](docs/USER_GUIDE.md) · [동작 원리](docs/ARCHITECTURE.md) · [실행 기록과 검증](docs/EVALUATION.md) · [문제 해결](docs/TROUBLESHOOTING.md)

**해커톤 제출 당시 기록** · [실행 기록 16건](docs/sample-run/report.md)에서 11번의 첫 수업, 08번의 기존 노트 답변과 09번의 [새 문제와 해설](docs/sample-run/practice.md)을 확인하세요. [설명 수준만 바꾼 비교](docs/sample-run/level-only.md)에서도 같은 입력을 사용했습니다.

설치와 모델 준비가 끝났다면 `uv run python scripts/replay.py --only evt-0001`으로 첫 질문과 같은 ID의 재수신 두 건을 재생할 수 있습니다. 일정 제안은 예제에 따라 거절됩니다.

![도구 사용과 함수 호출을 선택한 예제 학습자의 화면. 왼쪽에 개념과 자료, 가운데에 칠판, 오른쪽에 대화가 있습니다.](docs/assets/screen-dark.jpg)

## 처음 실행하기

Python 3.12 이상, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com)가 필요합니다. Ollama를 먼저 실행하고 아래 명령을 실행합니다. ZIP을 받았다면 압축을 푼 프로젝트 폴더에서 `uv sync --locked`부터 시작하세요.

```bash
git clone https://github.com/euisuk-chung/sensai.git
cd sensai
uv sync --locked
ollama pull qwen3-vl:8b-instruct
uv run sensai init --from examples/demo
uv run sensai serve
```

[로컬 학습 화면](http://127.0.0.1:8765)을 엽니다. 기본 모델은 로컬에서 실행되며 API 키가 필요 없습니다. 의존성과 모델은 처음에 다운로드합니다. 개인용 빈 작업 공간을 만들려면 예제 초기화 대신 `uv run sensai init`을 한 번 실행하세요. 기존 작업 공간을 보존하면서 바꾸는 법은 [설정 안내](docs/CONFIGURATION.md)를 참고하세요.

## 처음 배우는 개념이라면

예제에서 첫 설정을 **나중에**로 닫고 **자유 질문**에 “에이전트의 장기 기억은 단기 기억이랑 뭐가 달라?”라고 적어 보세요. 예제에 자료는 있지만 아직 이 개념의 수업 기록은 없습니다. 새 노트와 설명을 확인한 뒤 같은 대화방에 다음 질문을 남길 수 있습니다. 복습 일정은 승인해야 로컬 캘린더에 들어갑니다.

![자유 질문에서 시작한 에이전트의 기억 수업](docs/assets/new-concept.jpg)

## 이미 배운 개념이라면

1. 왼쪽에서 **도구 사용과 함수 호출**을 고릅니다. 지난 오답을 펼친 뒤 체크된 자료의 파일 이름을 눌러 원문을 확인합니다.
2. 대화에 “함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.”라고 적습니다. 일정 제안이 뜨면 거절해도 수업 준비는 계속됩니다.
3. 칠판의 **이 설명의 근거 보기**에서 인용문을 대조하고, **문제**에서 답을 제출해 보세요. 새 연습이 생기면 **이전 답안과 해설**에서 직전 풀이를 확인할 수 있습니다.
4. **설정 → 말로 바꾸기**에 “하루 10분으로”를 입력한 뒤 **일정 → 오늘의 수업**에서 배정 시간을 확인하고 활동을 눌러 도식이나 문제를 엽니다.

로컬 모델은 한 질문에 수 분이 걸릴 수 있고 결과는 실행마다 달라집니다. [예제 기록](docs/sample-run/report.md)에서 모델을 실행하지 않고도 판단과 결과물을 살펴볼 수 있습니다.

## 무엇을 자동화하나요?

| 변화 | SensAI의 동작 | 확인할 곳 |
| --- | --- | --- |
| 처음 묻는 개념 | 관련 자료와 학습 수준을 토대로 새 개념 노트와 설명을 만듭니다. | 개념 목록과 새 대화방 |
| 같은 개념을 다시 질문 | 학습 이력과 자료를 읽고 설명과 확인 문제를 준비합니다. | 칠판의 설명 수준과 근거 |
| 오답 또는 채점 정정 | 추가 연습을 선택했다면 오답을 기록하고 같은 난이도에서 다른 예로 다시 설명합니다. | 오답 기록, 이전 답안과 해설 |
| 같은 내용의 노트를 재등록 | 코드가 중복을 확인하면 모델 호출 없이 수업 추가를 건너뜁니다. | 기록 → 전체 |
| 익힌 개념을 다시 질문 | 기존 노트로 답할 수 있으면 관련 대목을 보여 줍니다. 난이도를 직접 고르면 그 수준의 새 수업을 요청합니다. | 개념 대화방 |
| 복습 일정 제안 | 승인한 항목만 로컬 캘린더 파일에 넣습니다. | 일정 → 캘린더 파일 |

LangChain Deep Agents가 읽기 전용 판단과 제한된 경로의 결과물 작성을 맡습니다. 서버가 자료 중복, 인용문 일치, 산출물 구성과 승인 여부를 확인합니다. 모델의 설명이나 채점에는 오류가 있을 수 있습니다. 근거와 해설을 확인하고 화면에서 채점을 정정할 수 있습니다.

## 검증과 개발

[과목별 API 검증 결과](docs/SUBJECT_EVALUATION.md)에서 수학·국어·과학·영어의 네 난이도와 오답 후 수업이 어떻게 달라졌는지 확인할 수 있습니다. `uv run python scripts/subject_eval.py`는 모델을 호출하지 않고 예제 목록을 표시합니다.

```bash
uv run pytest -q -rs
uv run python scripts/replay.py
```

첫 명령은 모델을 호출하지 않습니다. 두 번째 명령은 예제를 별도 폴더에 복사해 16개 이벤트를 처리하고 기대 결과와 비교합니다. [검증 범위와 한계](docs/EVALUATION.md)에서 실행 조건과 실제 측정값을 확인하세요.

| 경로 | 역할 |
| --- | --- |
| `sensai/` | CLI, 웹 UI, 판단·실행, 채점, 학습 기록 |
| `config/` · `skills/` | 모델 역할 설정과 8개 교수법 지침 |
| `examples/demo/` · `evals/` | 예제 학습자, 사건 순서와 기대 결과 |
| `scripts/` · `tests/` | 재생, 비교, 보고서, 회귀 테스트 |
| `docs/` | 설치·사용·구조·검증 안내와 화면 자료 |

## 데이터와 한계

단일 사용자가 자신의 컴퓨터에서 실행하는 서비스입니다. 기본 작업 공간은 `data/`이며 설정 키는 `.env`에 저장됩니다. API 모델과 웹 검색은 별도 선택 사항입니다. 활성화 전에 [외부 전송과 키 관리](SECURITY.md)를 확인하세요. 텍스트 기반 PDF를 지원하며 스캔 문서의 OCR과 외부 일정 서비스 동기화는 지원하지 않습니다.

## 프로젝트

2026 LangChain Personal Agent Hackathon을 위해 만든 프로젝트입니다. [기여 안내](CONTRIBUTING.md) · [MIT 라이선스](LICENSE)

수업 구성은 [OpenMAIC](https://github.com/THU-MAIC/OpenMAIC), 로컬 실행 설계는 [OpenJarvis](https://github.com/open-jarvis/openjarvis), 화면 구성은 [adewaskar/jarvis](https://github.com/adewaskar/jarvis)와 [Astryx](https://github.com/meta/astryx)를 참고했습니다. 화면은 HTML, CSS, JavaScript와 자체 SVG로 구성했습니다.
