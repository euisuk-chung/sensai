"""실제 브라우저에서 배치와 상호작용을 확인한다. 모델과 외부 API는 부르지 않는다."""

import asyncio
import shutil
import socket
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from conftest import register_fixture, with_practice
from sensai import grading
from sensai.server import ThreadingHTTPServer, make_handler

pytest.importorskip("websockets")
import browser_cdp


def test_study_ui(tmp_path, monkeypatch):
    if not Path(browser_cdp.CHROME).is_file():
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        if not chrome:
            pytest.skip("Chrome 또는 Chromium이 필요합니다")
        monkeypatch.setattr(browser_cdp, "CHROME", chrome)
    # 저장 요청은 HTTP까지 확인하되 로컬 설정 파일에 접근하지 않는다.
    apply = Mock(return_value=None)
    monkeypatch.setattr("sensai.server.llm_settings.apply", apply)
    app, path = with_practice(tmp_path)
    monkeypatch.setattr(grading, "grade", lambda *_: grading.Grade(grading.WRONG, "model", "실행 주체를 다시 확인해 보세요."))
    plan = "/knowledge/_plans/plan.md"
    file = app.ws.resolve(plan)
    file.parent.mkdir(exist_ok=True)
    file.write_text("""---
date: 2026-12-13
steps:
- {concept: tool-calling, title: 함수 호출, minutes: 5, scene: 1, task: 두 역할을 나누어 설명하기}
- {concept: tool-calling, title: 함수 호출, minutes: 5, scene: 3, task: 문제 풀고 해설 확인하기}
---
- [5분] 설명
- [5분] 적용
""")
    app.store().add_output(plan, "evt-plan", "plan", None)
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(_check_ui(server.server_port, app, path))
        finally:
            server.shutdown()
    apply.assert_called_once()
    assert sorted(apply.call_args.kwargs["keys"].values()) == ["test-model", "test-web"]


async def _check_ui(port, app, path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        debug_port = sock.getsockname()[1]
    async with browser_cdp.Chrome(port=debug_port) as tab:
        js = tab.js

        async def wait_for(condition):
            async with asyncio.timeout(8):
                while not await js(condition):
                    await asyncio.sleep(.05)

        await tab.size(1440, 900)
        await tab.call("Page.navigate", url=f"http://127.0.0.1:{port}/")
        await wait_for("document.querySelector('#concepts .toc') !== null")
        await js("$('meLater').click(); openBoard('tool-calling')")
        await wait_for("board.data?.concept.id === 'tool-calling'")
        await js("document.querySelector('#scenes button').focus()")
        await tab.call("Input.dispatchKeyEvent", type="keyDown", key="ArrowRight")
        assert await js("document.activeElement === $('scenes').children[1] && board.scene === 1")
        for width, height, index, scene in [(1920, 1080, 0, 1), (800, 500, 1, 3)]:
            await tab.size(width, height)
            await js("$('schedOpen').click()")
            await wait_for("document.querySelectorAll('.studyStep').length === 2")
            assert await js("$('plan').scrollWidth <= $('plan').clientWidth && $('plan').innerText.includes('10분')")
            await js(f"document.querySelectorAll('.studyStep')[{index}].click()")
            await wait_for(f"$('side').hidden && board.scene === {scene} && board.data?.concept.id === 'tool-calling'")
        await tab.size(1440, 900)
        await js("setRoom('')")
        await wait_for("$('talkWhat').textContent === '자유 질문'")
        assert await js("document.querySelectorAll('[data-example]').length === 3")
        assert await js("$('lessonLevel').length === 5 && $('newLevel').length === 5")
        await js("$('lessonLevel').value='전문가'; document.querySelector('[data-example]').click()")
        assert await js("document.activeElement === $('text') && !!$('text').value")
        await js("$('text').value='초안'; document.querySelector('[data-example]').click()")
        assert await js("$('text').value === '초안'")
        assert await js("""(() => {
            const box = document.createElement('div'), fence = String.fromCharCode(96).repeat(3);
            box.innerHTML = md(['1. 통분','2. 덧셈',fence,'  <b>  1/2',fence].join('\\n'));
            return box.querySelectorAll('ol li').length === 2 && box.querySelector('pre').textContent === '  <b>  1/2';
        })()""")
        assert await js("""(() => {
            const enter = init => $('text').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',cancelable:true,...init}));
            return enter({isComposing:true}) && enter({shiftKey:true});
        })()""")
        # 같은 탭에서 문제와 질문을 작성한 채 창을 반복해서 줄였다가 키운다.
        await js("openBoard('tool-calling'); $('scenes').children[3].click()")
        await wait_for("!!$('ans1')")
        assert await js("$('lessonLevel').value === '' && $('lessonLevel').options[0].text.includes('심화')")
        await js("setRoom('')")
        assert await js("$('lessonLevel').value === '전문가' && $('text').value === '초안'")
        await js("openBoard('tool-calling'); setScene(3); $('follow1').click(); setScene(0); setScene(3)")
        await js("""$('lessonLevel').value='입문'; $('ans1').value='작성 중인 답'; $('ans1').dispatchEvent(new Event('input'));
                    $('text').value='질문 초안'; $('text').focus()""")
        sizes = [
            (1920, 1080), (1600, 810), (1280, 720), (1100, 585), (1100, 584), (1100, 480),
            (1099, 480), (900, 640), (800, 500), (681, 480), (1099, 720), (1100, 720), (1440, 900),
        ]
        for width, height in sizes:
            await check_layout(tab, width, height)
            assert await js("!$('follow1').checked && $('lessonLevel').value === '입문'")
            assert await js("document.activeElement === $('text')"), (width, height)
            assert await js("$('ans1').value === '작성 중인 답' && $('text').value === '질문 초안'")
            assert await js("$('boardConcept').value === 'tool-calling' && $('scenes').children[3].ariaPressed === 'true'")
        await tab.size(900, 720)
        await js("$('studyToggle').click()")
        await check_layout(tab, 681, 480, library=True)
        await check_layout(tab, 800, 560, library=True)
        await js("$('srcOpen').click(); $('srcTabPaste').click(); $('srcText').value='개인 노트'")
        for width, height in [(1366, 768), (760, 500)]:
            await tab.size(width, height)
            assert await js("""$('src').open && $('srcText').value === '개인 노트' &&
                $('src').scrollWidth <= $('src').clientWidth && $('src').offsetWidth <= innerWidth""")
        await js("$('src').close(); $('studyToggle').click()")
        await check_layout(tab, 900, 640)
        assert await js("$('ans1').value === '작성 중인 답' && $('text').value === '질문 초안'")
        await js("$('llmOpen').click(); $('conn').open=true")
        await wait_for("!!document.querySelector('#webKeys [data-key]')")
        for width, height in [(1440, 900), (700, 480), (1280, 720)]:
            await tab.size(width, height)
            assert await js("""!$('side').hidden && $('conn').open && $('side').dataset.tab === 'set' &&
                $('side').getBoundingClientRect().right === innerWidth &&
                $('side').querySelector('.body').scrollWidth <= $('side').clientWidth""")
        await js("""document.querySelector('#llmKeys [data-key]').value='test-model';
            document.querySelector('#webKeys [data-key]').value='test-web'; $('llmSave').click()""")
        await wait_for("$('llmMsg').textContent.includes('저장')")
        await tab.call("Input.dispatchKeyEvent", type="keyDown", key="Escape")
        assert await js("$('side').hidden && document.activeElement === $('llmOpen')")

        # 가상의 긴 개념 목록과 승인 요청을 상태 응답에 덧붙인다. 실제 일정은 건드리지 않는다.
        await js("""window.realFetch = window.fetch;
            window.fetch = async (url, opts) => {
                if (!url.startsWith('/api/state')) return realFetch(url, opts);
                if (window.simulateFailure) return new Response('', {status:503});
                const s = await (await realFetch(url, opts)).json();
                for (let i=0; i<45; i++) s.concepts.push({...s.concepts[0], id:'demo-'+i,
                    title:'VeryLongConcept'.repeat(8)+i, reviewable:true});
                if (window.simulateApproval) s.pending = [{event:'test-wait', concept:'tool-calling',
                    reason:'복습 확인', requests:[{name:'update_calendar',
                    args:{date:'2026-12-14', title:'복습'.repeat(85)}}]}];
                return Response.json(s);
            }; refresh()""")
        await wait_for("document.querySelectorAll('#concepts .toc').length >= 46")
        for theme in ["light", "dark"]:
            await js(f"setTheme('{theme}')")
            for width, height in [(1600, 900), (1100, 480), (1099, 480), (681, 480)]:
                await check_layout(tab, width, height)
        await js("window.simulateApproval=true; refresh()")
        await wait_for("$('ask').open")
        for width in (681, 1440, 900):
            await tab.size(width, 500)
            assert await js("""(() => {
                const [a,b] = [...document.querySelectorAll('#pending .choices button')].map(x=>x.getBoundingClientRect());
                return a.top === b.top && a.right < b.left && b.right < innerWidth &&
                    $('pending').scrollWidth <= $('pending').clientWidth && $('ask').open;
            })()""")
        await js("$('askLater').click(); refresh()")
        assert await js("!$('ask').open && $('status').role==='button'")
        await js("$('status').click()")
        assert await js("$('ask').open")
        await js("window.simulateApproval=false; refresh()")
        await wait_for("!$('ask').open")
        await js("window.simulateFailure=true; refresh()")
        await wait_for("!$('offline').hidden")
        await js("window.simulateFailure=false")
        await wait_for("$('offline').hidden")
        assert await js("$('ans1').value === '작성 중인 답' && $('text').value === '질문 초안'")

        # 실제 HTTP 채점과 다음 연습 게시 사이에 다른 답을 입력한다.
        await js("document.querySelector('#ans1 + .row button').click()")
        await wait_for("!!document.querySelector('.q.wrong')")
        assert await js("document.querySelector('.wrong').innerText.includes('애플리케이션')")
        await js("$('ans2').focus()")
        await tab.call("Input.insertText", text="다음 풀이")
        new = path.replace("p.md", "next.md")
        shutil.copyfile(app.ws.resolve(path), app.ws.resolve(new))
        register_fixture(app, new)
        app.store().add_output(new, "evt-next", "practice", "tool-calling")
        await js("refresh()")
        await wait_for("!$('nextPractice').hidden")
        await tab.size(681, 480)
        assert await js("""document.activeElement === $('ans2') && $('ans2').value==='다음 풀이' &&
            $('nextPractice').scrollWidth <= $('nextPractice').clientWidth &&
            board.data.practice.event==='evt-x' && !('answer' in board.data.practice.questions[1])""")
        await js("document.querySelector('#nextPractice .primary').click()")
        await wait_for("!!$('history') && board.data.practice.event==='evt-next'")
        await js("$('history').querySelector('summary').click()")
        assert await js("""$('history').innerText.includes('작성 중인 답') && $('ans1').value==='' &&
            $('nextPractice').hidden && !('answer' in board.data.practice.questions[0])""")
        await js("$('resumePractice').click()")
        await wait_for("board.data.practice.event==='evt-x' && !$('nextPractice').hidden")
        assert await js("$('ans2').value==='다음 풀이'")
        await tab.call("Page.reload")
        await wait_for("document.querySelector('#concepts .toc') !== null")
        assert await js("!$('me').open")


async def check_layout(tab, width, height, *, library=False):
    """창 크기를 바꾼 다음 프레임에서 실제 패널 위치와 조작 영역을 확인한다."""
    await tab.size(width, height)
    metrics = await tab.js("""new Promise(resolve => requestAnimationFrame(() => {
        const visible = s => [...document.querySelectorAll(s)].filter(el => el.offsetWidth);
        const panels = visible('.toc-sec, .board, .talk').map(el => el.getBoundingClientRect());
        const forms = visible('#newConcept, #say');
        const controls = 'header,main,.talk,.board,.tray,.toc-sec,.srcs,.source-actions,#scenes,#chips,#chat,#say,#boardScroll,.level-picker,#newConcept';
        resolve({
            columns: panels.length,
            aligned: new Set(panels.map(r => r.top)).size === 1,
            separated: panels.every((r,i) => panels.every((s,j) => i===j || r.right<=s.left || s.right<=r.left)),
            toggle: !!$('studyToggle').offsetWidth,
            board: !!$('boardBody').offsetWidth,
            library: !!$('studyPanels').offsetWidth,
            tabs: new Set(visible('#scenes button').map(el => el.offsetTop)).size,
            fields: forms.every(f => f.querySelector('input,textarea').offsetHeight === f.querySelector('button').offsetHeight),
            overflow: visible(controls).filter(el => el.scrollWidth > el.clientWidth+1).map(el => el.id || el.className),
            actions: visible('#say button, #lessonLevel, #srcOpen, #studyToggle').every(el => {
                const r = el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
            }),
            chat: $('chat').clientHeight,
        });
    }))""")
    wide = width >= 1100
    assert metrics is not None, (width, height)
    assert metrics["columns"] == (3 if wide else 2), (width, height, metrics)
    assert metrics["toggle"] == (not wide) and metrics["library"] == (wide or library), (width, height, metrics)
    assert metrics["board"] == (not library) and metrics["tabs"] == (0 if library else 1), (width, height, metrics)
    assert metrics["aligned"] and metrics["separated"] and metrics["fields"], (width, height, metrics)
    assert not metrics["overflow"] and metrics["actions"] and metrics["chat"] > 0, (width, height, metrics)
