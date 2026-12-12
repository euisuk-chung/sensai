---
id: tool-calling
title: 도구 사용과 함수 호출
mastery: 익히는 중
last_level: 전공자
questions: 1
next_review: 2026-12-09
sources:
- /sources/tool-calling-notes.md
misconceptions:
- event: evt-h001
  at: 2026-12-05
  text: 모델이 함수를 직접 실행한다고 답함
  status: 유효
---

# 개념: 도구 사용과 함수 호출

## 전공자 수준 설명
모델은 함수를 직접 실행하지 않는다. 모델은 호출할 함수의 이름과 인자를 구조화된 형식으로 출력하고, 실행은 애플리케이션이 맡은 뒤 결과를 모델에게 다시 돌려준다.
