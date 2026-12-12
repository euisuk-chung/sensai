<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.png">
  <img src="docs/assets/hero.png" alt="SensAI" width="100%">
</picture>

# SensAI · 다시 틀린 곳부터 시작하는 개인 AI 튜터

어제 공부한 함수 호출을 오늘 또 틀렸다면, 어디부터 다시 보면 좋을까요? SensAI는 질문과 오답을 **개념별로** 묶습니다. 지난 답과 자료를 꺼내 설명 수준을 조절하고, 다시 풀 문제와 오늘의 공부 순서를 준비합니다.

[English quickstart](docs/QUICKSTART.en.md) · [사용법](docs/USER_GUIDE.md) · [동작 원리](docs/ARCHITECTURE.md) · [실행 기록과 검증](docs/EVALUATION.md) · [문제 해결](docs/TROUBLESHOOTING.md)

![도구 사용과 함수 호출을 선택한 예제 학습자의 화면. 왼쪽에 개념과 자료, 가운데에 칠판, 오른쪽에 대화가 있습니다.](docs/assets/screen-dark.jpg)

## 처음 실행하기

레포를 내려받거나 ZIP을 푼 뒤 **저장소 최상위 폴더**에서 실행합니다. Python 3.12, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com)가 필요합니다. Ollama를 먼저 실행하고 아래 명령으로 모델을 준비합니다.

```bash
uv sync --locked
ollama pull qwen3-vl:8b-instruct
uv run sensai init --from examples/demo
uv run sensai serve
```

[로컬 학습 화면](http://127.0.0.1:8765)을 엽니다. 기본 모델은 로컬에서 실행되며 API 키가 필요 없습니다. 의존성과 모델은 처음에 다운로드합니다. 개인용 빈 작업 공간을 만들려면 예제 초기화 대신 `uv run sensai init`을 한 번 실행하세요. 기존 작업 공간을 보존하면서 바꾸는 법은 [설정 안내](docs/CONFIGURATION.md)를 참고하세요.

## 첫 수업 해 보기

1. 예제에서는 첫 설정을 **나중에**로 닫고 **도구 사용과 함수 호출**을 고릅니다. 지난 오답을 펼친 뒤 체크된 자료의 파일 이름을 눌러 원문을 확인합니다.
2. 대화에 “함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.”라고 적습니다. 일정 제안이 뜨면 거절해도 수업 준비는 계속됩니다.
3. 칠판의 **이 설명의 근거 보기**에서 인용문을 대조하고, **문제**에서 답을 제출해 보세요. 새 연습이 생기면 **이전 답안과 해설**에서 직전 풀이를 확인할 수 있습니다.
4. **설정 → 말로 바꾸기**에 “하루 10분으로”를 입력한 뒤 **일정 → 오늘의 수업**에서 실제로 배정된 분량을 봅니다.

로컬 모델은 한 질문에 수 분이 걸릴 수 있고 결과는 실행마다 달라집니다. [예제 기록](docs/sample-run/report.md)에서 모델을 실행하지 않고도 판단과 결과물을 살펴볼 수 있습니다.

## 무엇을 자동화하나요?

| 변화 | SensAI의 동작 | 확인할 곳 |
| --- | --- | --- |
| 같은 개념을 다시 질문 | 학습 이력과 자료를 읽고 설명과 확인 문제를 준비합니다. | 칠판의 설명 수준과 근거 |
| 오답 또는 채점 정정 | 오해를 기록하거나 정정하고 연습을 다시 준비할지 판단합니다. | 오답 기록, 이전 답안과 해설 |
| 같은 내용의 노트를 재등록 | 코드가 중복을 확인하면 모델 호출 없이 수업 추가를 건너뜁니다. | 기록 → 전체 |
| 복습 일정 제안 | 승인한 항목만 로컬 캘린더 파일에 넣습니다. | 일정 → 캘린더 파일 |

LangChain Deep Agents가 읽기 전용 판단과 제한된 경로의 결과물 작성을 맡습니다. 서버가 자료 중복, 인용문 일치, 산출물 구성과 승인 여부를 확인합니다. 모델의 설명이나 채점에는 오류가 있을 수 있습니다. 근거와 해설을 확인하고 화면에서 채점을 정정할 수 있습니다.

## 검증과 개발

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
