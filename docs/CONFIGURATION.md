# 모델과 작업 공간 설정

기본값은 [모델 설정](../config/sensai.yaml)과 [환경 변수 예시](../.env.example)에 있습니다. 처음에는 **local**로 시작합니다. 웹의 **설정 → 연결**에서 프리셋을 고르고 저장한 다음 **저장된 연결 확인**을 누릅니다. API 모델은 연결 확인에도 호출 비용이 생길 수 있습니다.

| 프리셋 | 모델 구성 | 필요한 키 |
| --- | --- | --- |
| `local` | Ollama의 qwen3-vl:8b-instruct | 없음 |
| `hybrid` | 로컬 우선. 클라우드를 허용하면 일부 역할에 Anthropic 후보 추가 | 외부 호출 시 `ANTHROPIC_API_KEY` |
| `api` | Anthropic Sonnet 5.5, 채점은 Haiku 5.5 | `ANTHROPIC_API_KEY` |
| `api-gemini` | Google Gemini 3.8 Flash | `GOOGLE_API_KEY` |
| `api-openai` | OpenAI GPT-6.1 Sol | `OPENAI_API_KEY` |

모델 이름은 저장소에 설정된 값입니다. 계정별 접근 권한과 모델 제공 여부를 확인하세요. 실사용 검증 범위는 [측정 기록](EVALUATION.md)에 따로 표시했습니다. `tutor`, `vision`, `research`, `grade`의 우선순위는 역할별로 다릅니다. hybrid가 모든 실패를 자동으로 복구하지는 않습니다.

## 환경 변수로 바꾸기

루트에 `.env`가 없을 때만 `cp -n .env.example .env`로 복사합니다. 편집기에서 값을 수정하고 서비스를 다시 시작합니다. 셸에 설정된 값은 시작 시 파일보다 우선합니다.

- `SENSAI_PRESET`은 위 프리셋 이름입니다.
- `SENSAI_ALLOW_CLOUD=true`는 외부 모델을 허용합니다. API 전용 프리셋에는 이 설정과 제공자 키가 모두 필요합니다.
- `SENSAI_ALLOW_WEB=true`와 `TAVILY_API_KEY`는 웹 검색용입니다. 모델 설정과 독립적입니다. 자료로 추가하기 전에도 검색어는 전송됩니다.
- 로컬 전용으로 되돌리려면 `local`을 선택하고 두 허용 값을 `false`로 둡니다. 외부 추적 도구를 사용 중이라면 해당 설정도 확인하세요.

## 학습자별 폴더

기본 폴더는 `data/`입니다. 새 폴더 경로를 같은 셸에서 지정합니다.

```bash
export SENSAI_HOME="$HOME/sensai-study"
uv run sensai init
uv run sensai serve
```

다시 열 때도 같은 경로를 지정하고 `serve`만 실행합니다. `unset SENSAI_HOME`을 실행하면 셸에서 지정한 경로가 해제됩니다. 키와 연결 설정은 작업 폴더를 나누어도 공유될 수 있습니다.

백업할 때는 서버를 종료한 뒤 작업 폴더 전체를 복사하세요. `profile/`, `knowledge/`, `sources/` 외에 데이터베이스와 실행 로그도 필요합니다. 공개용 ZIP에는 개인 폴더나 `.env`를 포함하지 마세요.
