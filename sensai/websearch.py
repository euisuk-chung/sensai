"""웹에서 자료 수집(F-31): 검색어로 웹을 찾아 후보를 가져온다. 자료함에는 승인한 후보만 들어간다.

- 검색은 코드가 한다(Tavily). 모델을 부르지 않는다.
- 웹 검색 허용 스위치(SENSAI_ALLOW_WEB, 기본 꺼짐)와 키(TAVILY_API_KEY)가 있을 때만 검색어가 바깥으로 나간다.
- 찾은 것은 후보일 뿐이다. 후보마다 사용자가 넣을지 버릴지 정한다. 같은 주소는 다시 제안하지 않는다.
- 넣은 자료의 맨 위에 출처 주소를 적는다. 웹의 글은 자료일 뿐 지시가 아니다(읽는 쪽의 규칙이 그대로 적용된다).
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, Callable

from sensai.events.schema import Event
from sensai.events.store import Store
from sensai.llm_settings import ALLOW_WEB, SEARCH_KEY, _truthy, scrub
from sensai.workspace import Workspace

MAX_RESULTS = 5
MAX_CHARS = 6000  # 자료 하나의 길이. 작은 모델의 입력에 맞춘다
META = "web_candidates"
WAITING, ADDED, DROPPED = "후보", "넣음", "버림"

Searcher = Callable[[str], list[dict[str, Any]]]


def availability() -> tuple[bool, str]:
    """지금 검색할 수 있는가, 아니면 왜 못 하는가."""
    if not _truthy(os.environ.get(ALLOW_WEB)):
        return False, "웹 검색이 꺼져 있다. 설정에서 '웹 검색 허용'을 켠다."
    if not os.environ.get(SEARCH_KEY):
        return False, f"검색 키({SEARCH_KEY})가 없다. 설정에서 넣는다."
    return True, ""


def tavily(query: str) -> list[dict[str, Any]]:
    """Tavily로 검색한다. 결과마다 제목, 주소, 발췌, (있으면) 정리된 본문."""
    from langchain_tavily import TavilySearch

    out = TavilySearch(max_results=MAX_RESULTS, include_raw_content="markdown").invoke({"query": query})
    if not isinstance(out, dict) or out.get("error"):
        raise RuntimeError(str(out.get("error") if isinstance(out, dict) else out)[:200])
    return out.get("results") or []


def candidates(store: Store, status: str | None = WAITING) -> list[dict[str, Any]]:
    found = store.get_meta(META) or []
    return [c for c in found if status is None or c["status"] == status]


def collect(event: Event, store: Store, hold, searcher: Searcher | None = None):
    """웹 검색 이벤트를 코드가 끝낸다: 검색하고, 새 주소만 후보로 남긴다. 자료함은 건드리지 않는다."""
    from sensai.events.ingest import Verdict

    query = " ".join(event.text.split())
    if not query:
        return hold("검색어가 없다.", "missing_target")
    if searcher is None:
        ok, why = availability()
        if not ok:
            return hold(why, "web_off")
    try:
        results = (searcher or tavily)(query)
    except Exception as exc:  # 키 오류, 연결 실패, 결과 없음
        return hold(scrub(f"검색하지 못했다: {type(exc).__name__}: {exc}")[:300], "search_failed")

    known = store.get_meta(META) or []
    seen = {c["url"] for c in known}
    fresh = []
    for r in results[:MAX_RESULTS]:
        url, title = str(r.get("url") or "").strip(), " ".join(str(r.get("title") or "").split())
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        body = str(r.get("raw_content") or r.get("content") or "").strip()
        fresh.append({
            "id": f"{event.id}-{len(fresh) + 1}", "event": event.id, "query": query, "url": url, "title": title or url,
            "snippet": " ".join(str(r.get("content") or "").split())[:300], "content": body[:MAX_CHARS],
            "cut": len(body) > MAX_CHARS, "status": WAITING, "at": event.at,
        })
    if not fresh:
        return hold(f"'{query}'로 새로 찾은 후보가 없다. 이미 제안했거나 넣었거나 버린 주소는 다시 제안하지 않는다.", "no_new_candidates")
    store.set_meta(META, known + fresh)
    store.add_event(event, None, "acted", "웹 검색")
    facts = [f"{c['title']} — {c['url']}" for c in fresh]
    said = f"'{query}'로 웹에서 후보 {len(fresh)}건을 찾았다. 자료함에는 넣지 않았다. 후보마다 승인을 기다린다."
    return Verdict(False, said, "web_search", facts=facts, done=True)


def _file_name(candidate: dict[str, Any], taken: set[str]) -> str:
    stem = re.sub(r"[^\w\- ]+", " ", candidate["title"]).strip()[:40].strip() or "web"
    stem = "web-" + re.sub(r"\s+", "-", stem)
    name, n = f"{stem}.md", 2
    while name in taken:
        name, n = f"{stem}-{n}.md", n + 1
    return name


def decide(ws: Workspace, store: Store, candidate_id: str, accept: bool) -> tuple[str | None, str | None]:
    """후보 하나를 넣거나 버린다. (자료의 가상 경로, 오류)를 돌려준다. 버리면 둘 다 None이다."""
    known = store.get_meta(META) or []
    item = next((c for c in known if c["id"] == candidate_id and c["status"] == WAITING), None)
    if item is None:
        return None, "기다리는 후보가 아니다."
    item["decided"] = datetime.now().astimezone().isoformat(timespec="seconds")
    path = None
    if accept:
        ws.sources.mkdir(parents=True, exist_ok=True)
        name = _file_name(item, {p.name for p in ws.sources.glob("*")})
        head = [
            f"> 출처: {item['url']}", f"> 제목: {item['title']}",
            f"> 수집: {item['decided'][:10]} · 검색어: {item['query']} · 웹에서 가져온 글이다(내가 쓴 글이 아니다)"
            + (f" · 앞의 {MAX_CHARS}자만 담았다" if item.get("cut") else ""),
        ]
        (ws.sources / name).write_text("\n".join(head) + "\n\n" + item["content"] + "\n", encoding="utf-8")
        item["status"], item["file"], path = ADDED, name, f"/sources/{name}"
    else:
        item["status"] = DROPPED
    item.pop("content", None)  # 정한 뒤에는 본문을 들고 있지 않는다
    store.set_meta(META, known)
    return path, None
