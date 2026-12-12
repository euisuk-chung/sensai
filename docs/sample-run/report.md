# 예제 학습자의 실제 실행 기록

로컬 실행 `20261213-001024-local`에서 나온 16건을 처리 순서대로 표시합니다. 날짜와 경로는 예제 작업 공간 기준입니다. [입력](../../examples/demo/events.yaml) · [평가 기준](../../evals/demo.yaml) · [측정 방법](../EVALUATION.md)

## 01 · evt-0001 · act · 일치

- 입력 · `{"type": "question", "text": "함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.", "concept": "tool-calling"}`
- 참조 · `/knowledge/ai-engineering/agentic-ai/concepts/tool-calling.md`에서 “모델은 함수를 직접 실행하지 않는다. 모델은 호출할 함수의 이름과 인자를 구조화된 형식으로 출력하고, 실행은 애플리케이션이 맡은 뒤 결과를 모델에게 다시 돌려준다.”
- 도구 · ls → read_file → read_file → read_file → read_file → Decision → ls → read_file → read_file → read_file → write_file → task → update_calendar
- 판단 · `model`  이전 설명 수준이 전공자였으나, 학생이 이해하지 못했기 때문에 입문 수준으로 설명을 재작성해야 한다.
- 결과 · /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0001.md · /knowledge/ai-engineering/agentic-ai/practice/tool-calling-evt-0001.md
- 사용자 선택 · update_calendar → reject
- 모델 10회 · 255.8초

## 02 · evt-0001 · hold · 일치

- 입력 · `{"type": "question", "text": "함수 호출이 뭔지 다시 설명해 줘. 저번 설명은 잘 이해가 안 됐어.", "concept": "tool-calling"}`
- 참조 · 이미 처리한 이벤트다(2번째 수신). 아무것도 새로 만들지 않는다.
- 도구 · 도구 호출 없음
- 판단 · `code:duplicate_event`  이미 처리한 이벤트다(2번째 수신). 아무것도 새로 만들지 않는다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 03 · evt-0002 · hold · 일치

- 입력 · `{"type": "question", "text": "고마워, 오늘도 잘 부탁해"}`
- 참조 · 인사·감사 같은 말이라 학습 계획을 바꿀 이유가 없다.
- 도구 · 도구 호출 없음
- 판단 · `code:chatter`  인사·감사 같은 말이라 학습 계획을 바꿀 이유가 없다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 04 · evt-0003 · act · 일치

- 입력 · `{"type": "source_added", "path": "/sources/agent-memory-notes.md"}`
- 참조 · `/sources/agent-memory-notes.md`에서 “장기 기억은 대화가 끝나도 남는 기록이다. 사용자의 선호나 지난 작업의 결과를 파일이나 저장소에 적어 두고 다음 대화에서 다시 읽는다.”
- 도구 · ls → read_file → read_file → read_file → read_file → read_file → write_file
- 판단 · `model`  자료는 에이전트의 기억 구조를 설명하며, 프로필에서 정한 '에이전틱 AI' 주제와 직접 연결된다. 수업 준비가 필요하다.
- 결과 · /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0003-agent-memory-notes.md
- 모델 10회 · 107.8초

## 05 · evt-0004 · hold · 일치

- 입력 · `{"type": "source_added", "path": "/sources/inbox-agent-memory-copy.md"}`
- 참조 · 같은 내용의 자료가 이미 있다(/sources/agent-memory-notes.md, evt-0003). 수업을 새로 만들지 않는다.
- 도구 · 도구 호출 없음
- 판단 · `code:duplicate_source`  같은 내용의 자료가 이미 있다(/sources/agent-memory-notes.md, evt-0003). 수업을 새로 만들지 않는다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 06 · evt-0005 · act · 일치

- 입력 · `{"type": "correction", "text": "채점 오류였다. 실제 답은 '애플리케이션'이었고 정답이다.", "corrects": "evt-h001", "changes": {"result": "정답"}}`
- 참조 · `/knowledge/ai-engineering/agentic-ai/practice/tool-calling-evt-0001.md`에서 “모델은 함수를 직접 실행하지 않는다. 모델은 호출할 함수의 이름과 인자를 구조화된 형식으로 출력하고, 실행은 애플리케이션이 맡은 뒤 결과를 모델에게 다시 돌려준다.”
- 도구 · ls → ls → ls → read_file → read_file → read_file → read_file → read_file → task
- 판단 · `model`  연습 파일(tool-calling-evt-0001.md)은 정정 전의 오개념(evt-h001)을 겨냥하고 있으며, 설명 수준이 '입문'으로 설정되어 있어 개념 노트의 마지막 설명 수준과 일치합니다. 따라서 연습을 다시 만들어야 합니다.
- 결과 · /knowledge/ai-engineering/agentic-ai/practice/tool-calling-evt-0005.md
- 모델 11회 · 191.1초

## 07 · evt-0006 · act · 일치

- 입력 · `{"type": "profile_changed", "changes": {"daily_minutes": 10}}`
- 참조 · `/profile/profile.yaml`에서 “daily_minutes: 10”
- 도구 · read_file → read_file → Decision → read_file → read_file → read_file → write_file
- 판단 · `model`  하루 학습 시간(daily_minutes)이 30분에서 10분으로 줄어들었으므로, 오늘 수업의 분량과 구성이 변경되어야 합니다.
- 결과 · /knowledge/_plans/2026-12-08-evt-0006.md
- 모델 7회 · 60.1초

## 08 · evt-0007 · hold · 일치

- 입력 · `{"type": "question", "text": "생각-행동-관찰 반복에서 관찰 다음에 뭘 하더라?", "concept": "react-loop"}`
- 참조 · `/knowledge/ai-engineering/agentic-ai/concepts/react-loop.md`에서 “mastery: 익힘”
- 도구 · ls → read_file → read_file → read_file
- 판단 · `model`  이 개념은 이미 익혀져 있으며, 유효한 오개념 기록도 없으므로 설명과 연습을 추가할 필요가 없습니다.
- 결과 · 새 수업 파일 없음
- 모델 6회 · 42.3초

## 09 · evt-0008 · act · 일치

- 입력 · `{"type": "quiz_result", "text": "확인 질문 '모델이 내놓는 것은 무엇인가?'에 '함수를 실행한 결과'라고 답함", "concept": "tool-calling", "changes": {"result": "오답"}}`
- 참조 · `/knowledge/ai-engineering/agentic-ai/concepts/tool-calling.md`에서 “모델은 함수를 직접 실행하지 않는다. 모델은 호출할 함수의 이름과 인자를 구조화된 형식으로 출력하고, 실행은 애플리케이션이 맡은 뒤 결과를 모델에게 다시 돌려준다.”
- 도구 · ls → read_file → read_file → read_file → read_file → read_file → Decision → ls → read_file → read_file → read_file → write_file → write_file → task → write_file
- 판단 · `model`  학생이 오답을 내놓았으며, 이전 설명 수준(입문)은 학생의 이해에 부족했기 때문에 ELI5 수준으로 새로운 설명과 확인 문제를 준비해야 한다.
- 결과 · /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0008.md · /knowledge/ai-engineering/agentic-ai/practice/tool-calling-evt-0008.md
- 모델 12회 · 296.6초

## 10 · evt-0009 · hold · 일치

- 입력 · `{"type": "quiz_result", "text": "확인 질문 '모델이 내놓는 것은 무엇인가?'에 '함수를 실행한 결과'라고 답함", "concept": "tool-calling", "changes": {"result": "오답"}}`
- 참조 · 같은 채점 기록이 다시 수집됐다. 연습을 늘리지 않는다.
- 도구 · 도구 호출 없음
- 판단 · `code:duplicate_record`  같은 채점 기록이 다시 수집됐다. 연습을 늘리지 않는다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 11 · evt-0010 · act · 일치

- 입력 · `{"type": "question", "text": "에이전트의 장기 기억은 단기 기억이랑 뭐가 달라?", "concept": "agent-memory"}`
- 참조 · `/sources/agent-memory-notes.md`에서 “# 소스: 에이전트의 기억 정리 노트 (직접 작성) 에이전트의 기억은 두 가지로 나눠 생각하면 쉽다. 단기 기억은 지금 대화의 내용이다. 대화가 길어지면 모델이 한 번에 읽을 수 있는 양을 넘기 때문에 오래된 부분을 요약하거나 덜어 낸다. 장기 기억은 대화가 끝나도 남는 기록이다. 사용자의 선호나 지난 작업의 결과를 파일이나 저장소에 적어 두고 다음 대화에서 다시 읽는다. 무엇을 장기 기억에 남길지는 에이전트가 정하거나 사용자가 직접 고친다. 기억에 적힌 내용이 오래됐을 수 있으므로 중요한 판단 전에는 원문을 다시 확인한다.”
- 도구 · ls → read_file → read_file → read_file → Decision → read_file → read_file → read_file → write_file → write_file → update_calendar
- 판단 · `model`  질문은 에이전트의 기억 개념과 관련되어 있으며, 프로필에서 정한 전공자 수준에 맞춰 설명할 수 있다.
- 결과 · /knowledge/ai-engineering/agentic-ai/concepts/agent-memory.md · /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0010.md
- 사용자 선택 · update_calendar → approve
- 모델 9회 · 150.0초

## 12 · evt-0011 · act · 일치

- 입력 · `{"type": "source_added", "path": "/sources/agent-memory-notes.md"}`
- 참조 · `/sources/agent-memory-notes.md`에서 “장기 기억은 다시 둘로 나눌 수 있다. 사용자에 대한 사실을 적어 두는 것과, 일을 하는 방법을 적어 두는 것이다.”
- 도구 · ls → read_file → read_file → read_file → Decision → read_file → read_file → read_file → write_file
- 판단 · `model`  새로운 버전에서 '장기 기억은 다시 둘로 나눌 수 있다. 사용자에 대한 사실을 적어 두는 것과, 일을 하는 방법을 적어 두는 것이다.'라는 내용이 추가되었고, 이는 이전 요약 수업의 내용과 관련이 있으며, 장기 기억의 구조를 더 명확히 설명하는 데 도움이 된다. 따라서 요약 수업을 다시 쓰어야 한다.
- 결과 · /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0011-agent-memory-notes.md
- 모델 10회 · 104.6초

## 13 · evt-0012 · hold · 일치

- 입력 · `{"type": "source_added", "path": "/sources/agent-memory-notes.md"}`
- 참조 · 자료가 다시 저장됐지만 공백과 빈 줄만 달라졌다. 요약 수업을 고칠 이유가 없다.
- 도구 · 도구 호출 없음
- 판단 · `code:no_change`  자료가 다시 저장됐지만 공백과 빈 줄만 달라졌다. 요약 수업을 고칠 이유가 없다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 14 · evt-0013 · act · 일치

- 입력 · `{"type": "review_due", "concept": "tool-calling"}`
- 참조 · `/knowledge/ai-engineering/agentic-ai/concepts/tool-calling.md`에서 “모델은 함수를 직접 실행하지 않는다. 모델은 호출할 함수의 이름과 인자를 구조화된 형식으로 출력하고, 실행은 애플리케이션이 맡은 뒤 결과를 모델에게 다시 돌려준다.”
- 도구 · read_file → read_file → read_file → Decision → ls → ls → ls → read_file → read_file → task
- 판단 · `model`  복습일이 됐고 개념 노트의 이해도가 '익힘'이 아니므로 복습 문제를 준비해야 합니다.
- 결과 · /knowledge/ai-engineering/agentic-ai/practice/tool-calling-evt-0013.md
- 모델 9회 · 175.1초

## 15 · evt-0014 · hold · 일치

- 입력 · `{"type": "review_due", "concept": "react-loop"}`
- 참조 · 그 사이에 익힌 개념이다. 복습 문제를 만들지 않는다.
- 도구 · 도구 호출 없음
- 판단 · `code:already_mastered`  그 사이에 익힌 개념이다. 복습 문제를 만들지 않는다.
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초

## 16 · evt-0015 · act · 일치

- 입력 · `{"type": "cancel", "corrects": "evt-0010"}`
- 참조 · 취소됨으로 표시: /knowledge/ai-engineering/agentic-ai/concepts/agent-memory.md / 취소됨으로 표시: /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0010.md / 캘린더에서 뺌: 2026-12-09 '복습: 에이전트의 기억'
- 도구 · 도구 호출 없음
- 판단 · `code:cancel`  사용자의 취소를 반영했다. 취소됨으로 표시: /knowledge/ai-engineering/agentic-ai/concepts/agent-memory.md / 취소됨으로 표시: /knowledge/ai-engineering/agentic-ai/research/2026-12-08-evt-0010.md / 캘린더에서 뺌: 2026-12-09 '복습: 에이전트의 기억'
- 결과 · 새 수업 파일 없음
- 모델 0회 · 0.0초
