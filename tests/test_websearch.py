"""웹에서 자료 수집: 스위치, 후보, 승인과 거절, 중복. 검색기는 가짜를 쓴다(바깥에 나가지 않는다)."""

from conftest import event

from sensai import websearch
from sensai.events import ingest

RESULTS = [
    {"title": "첫 글: 개요", "url": "https://example.org/a", "content": "짧은 발췌", "raw_content": "본문 " * 3000},
    {"title": "둘째 글", "url": "https://example.org/b", "content": "발췌 둘"},
    {"title": "주소가 이상한 것", "url": "javascript:alert(1)", "content": "x"},
]


def test_search_is_off_unless_switch_and_key_are_set(ws, store, monkeypatch):
    monkeypatch.delenv("SENSAI_ALLOW_WEB", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    held = ingest(event("w0", "web_search", text="도구 호출"), ws, store)
    assert (held.passed, held.rule) == (False, "web_off") and websearch.candidates(store) == []
    monkeypatch.setenv("SENSAI_ALLOW_WEB", "true")
    assert websearch.availability() == (False, "검색 키(TAVILY_API_KEY)가 없다. 설정에서 넣는다.")
    monkeypatch.setenv("TAVILY_API_KEY", "x" * 20)
    assert websearch.availability()[0]


def test_candidates_wait_for_a_decision_and_urls_are_not_proposed_twice(ws, store):
    hold = lambda reason, rule, _h=None: type("V", (), {"passed": False, "held_reason": reason, "rule": rule, "done": False})()
    before = {p.name for p in ws.sources.glob("*")}
    found = websearch.collect(event("w1", "web_search", text="도구  호출"), store, hold, searcher=lambda q: RESULTS)
    assert found.done and found.rule == "web_search" and len(found.facts) == 2
    waiting = websearch.candidates(store)
    assert [c["url"] for c in waiting] == ["https://example.org/a", "https://example.org/b"]
    assert len(waiting[0]["content"]) == websearch.MAX_CHARS and waiting[0]["cut"] and waiting[0]["query"] == "도구 호출"
    assert {p.name for p in ws.sources.glob("*")} == before                      # 고르기 전에는 자료함이 그대로다

    path, error = websearch.decide(ws, store, waiting[0]["id"], accept=True)
    text = ws.resolve(path).read_text(encoding="utf-8")
    assert error is None and path.startswith("/sources/web-") and text.startswith("> 출처: https://example.org/a")
    assert websearch.decide(ws, store, waiting[1]["id"], accept=False) == (None, None)
    assert websearch.decide(ws, store, waiting[1]["id"], accept=True)[1]          # 이미 정한 후보
    assert websearch.candidates(store) == [] and len(websearch.candidates(store, None)) == 2

    again = websearch.collect(event("w2", "web_search", text="도구 호출"), store, hold, searcher=lambda q: RESULTS)
    assert again.rule == "no_new_candidates"                                      # 넣었거나 버린 주소는 다시 제안하지 않는다

    def broken(_q):
        raise RuntimeError("401")

    assert websearch.collect(event("w3", "web_search", text="다른 것"), store, hold, searcher=broken).rule == "search_failed"
