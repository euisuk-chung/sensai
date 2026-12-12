# 예제 데이터: 재생용

한 사람의 작업 공간을 그대로 담은 폴더다. 재생기가 이 폴더를 복사해 `events.yaml`의 이벤트를 차례로 넣는다.
주제(에이전틱 AI)는 예시일 뿐이고, 글은 전부 이 저장소를 위해 직접 썼다.

    profile/profile.yaml   사용자의 목표와 선호
    knowledge/             지식 체계(도메인 › 주제 › 개념 · 리서치 항목)
    sources/               자료 원문(에이전트는 읽기만 한다)
    history.yaml           재생 전에 이미 처리된 기록
    events.yaml            재생할 이벤트와, 승인 요청에 대한 사용자의 답

실행: `uv run python scripts/replay.py`
