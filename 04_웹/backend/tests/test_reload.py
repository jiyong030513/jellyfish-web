"""DB 다시 불러오기(/api/reload)와 주간 갱신(update_all.py)의 재시도 테스트: DB·외부 인터넷 없이, 실제로 기다리지 않고 돈다.

실행: pytest -q   (04_웹/backend 폴더에서)
"""
import json
import os
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "..", "..", "02_데이터수집"))

META_항목 = {"보고기간", "보고연도", "해수욕장수", "불러온시각", "등급"}


class 시계:
    """time.monotonic / time.sleep 대신 쓰는 가짜 시계"""
    def __init__(self):
        self.t = 5.0          # 서버가 막 켜져 monotonic 값이 작은 경우
        self.잔 = []

    def monotonic(self):
        return self.t

    def sleep(self, 초):
        self.잔.append(초)
        self.t += 초


@pytest.fixture(autouse=True)
def DB_접속_금지(monkeypatch):
    import pymysql

    def 금지(*a, **k):
        raise AssertionError("테스트에서 실제 DB에 접속하려고 함")
    monkeypatch.setattr(pymysql, "connect", 금지)


# ---------------------------------------------------------------- 서버: POST /api/reload
@pytest.fixture
def 서버(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    from jellycast import guard

    s = types.SimpleNamespace(main=main, guard=guard, 시계=시계(), 읽은횟수=0, 오류=None, 읽기전=lambda: None)

    def 가짜_불러오기():
        s.읽은횟수 += 1
        s.읽기전()
        if s.오류:
            raise s.오류
        return s.읽은횟수

    monkeypatch.setattr(main, "전체_불러오기", 가짜_불러오기)
    monkeypatch.setattr(main, "위험도서비스", lambda n: types.SimpleNamespace(
        번호=n, 보고기간_표시="2014~2026", 보고연도="2014~2026년", 해수욕장=[1, 2, 3]))
    monkeypatch.setattr(main, "time", s.시계)
    monkeypatch.setattr(main, "_state", {"svc": None, "예측": {}, "불러온시각": None})
    monkeypatch.setattr(main, "_reload_시도", {"시각": None})
    guard.reset()
    main._startup()                    # 서버 시작 때 읽기 (1번째)
    s.client = TestClient(main.app)
    s.post = lambda: s.client.post("/api/reload")
    yield s
    guard.reset()


def test_시작_직후에도_바로_읽고_그_뒤_10분은_막음(서버):
    j = 서버.post().json()                                  # 시작 때 읽은 것은 시도로 세지 않음
    assert j["갱신됨"] is True and j["재시도초"] == 600 and 서버.읽은횟수 == 2
    assert META_항목 <= set(j)                              # 기존 응답 항목은 그대로
    서버.시계.t += 100.5
    j = 서버.post().json()
    assert j["갱신됨"] is False and j["재시도초"] == 500 and META_항목 <= set(j)
    서버.시계.t += 499
    assert 서버.post().json()["재시도초"] == 1
    assert 서버.읽은횟수 == 2
    서버.시계.t += 1
    assert 서버.post().json()["갱신됨"] is True and 서버.읽은횟수 == 3


def test_동시에_10번_눌러도_한_번만_읽고_기다리지_않음(서버):
    읽는중, 끝내기 = threading.Event(), threading.Event()

    def 멈춤():
        읽는중.set()
        assert 끝내기.wait(10)
    서버.읽기전 = 멈춤
    with ThreadPoolExecutor(10) as ex:
        try:
            첫 = ex.submit(서버.post)
            assert 읽는중.wait(10)
            나머지 = [ex.submit(서버.post) for _ in range(9)]
            답 = [f.result(timeout=10) for f in 나머지]      # 첫 요청이 아직 읽는 중인데도 모두 답이 옴
            assert not 첫.done()
        finally:
            끝내기.set()
        assert 첫.result(timeout=10).json()["갱신됨"] is True
    assert all(r.status_code == 200 and r.json()["갱신됨"] is False and r.json()["재시도초"] == 600 for r in 답)
    assert 서버.읽은횟수 == 2                               # 시작 1번 + 다시 불러오기 1번


def test_실패하면_503이고_기존_자료는_그대로_실패도_10분_제한(서버):
    옛 = 서버.main._state["svc"]
    서버.guard.cache_put(("질문",), {"answer": "옛 답"})
    서버.오류 = RuntimeError("비밀호스트 접속 실패")
    r = 서버.post()
    assert r.status_code == 503 and r.headers["retry-after"] == "600"
    assert r.json()["갱신됨"] is False and r.json()["재시도초"] == 600
    assert "비밀호스트" not in r.text                         # 오류 내용은 서버 기록에만
    assert 서버.main._state["svc"] is 옛 and 서버.client.get("/api/meta").status_code == 200
    assert 서버.guard.cache_get(("질문",))                    # 자료가 그대로이니 저장한 답도 그대로
    for _ in range(5):                                       # 실패 뒤 계속 눌러도 DB를 다시 읽지 않음
        r = 서버.post()
        assert r.status_code == 200 and r.json()["갱신됨"] is False
    assert 서버.읽은횟수 == 2
    서버.오류 = None
    서버.시계.t += 600                                       # 잠금이 풀려 있어 다시 가능
    assert 서버.post().json()["갱신됨"] is True
    assert 서버.main._state["svc"] is not 옛


def test_성공하면_상담봇_캐시만_비우고_횟수는_그대로(서버):
    g = 서버.guard
    g.take("1.1.1.1")
    g.cache_put(("질문",), {"answer": "옛 숫자"})
    assert 서버.post().json()["갱신됨"] is True
    assert g.cache_get(("질문",)) is None
    assert g._day["per_ip"] == {"1.1.1.1": 1} and g._day["global"] == 1
    g.cache_put(("질문",), {"answer": "새 숫자"})
    서버.post()                                              # 막힌 요청은 캐시를 비우지 않음
    assert g.cache_get(("질문",)) == {"answer": "새 숫자"}


# ---------------------------------------------------------------- update_all.py: 웹_갱신 (가짜 HTTP 서버)
@pytest.fixture
def 갱신(monkeypatch):
    """갱신.답 = [(상태 코드, 본문), ...] 순서대로 답하는 가짜 서버 (마지막 답은 계속 반복)"""
    import update_all
    g = types.SimpleNamespace(답=[], 받은=[], 시계=시계(), mod=update_all)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            code, body = g.답[min(len(g.받은), len(g.답) - 1)]
            g.받은.append(self.path)
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(update_all, "time", g.시계)
    g.url = f"http://127.0.0.1:{srv.server_port}/api/reload"
    yield g
    srv.shutdown()
    srv.server_close()


막힘 = (200, {"불러온시각": "2026-12-25 10:00:00", "갱신됨": False, "재시도초": 480})
성공 = (200, {"불러온시각": "2026-12-25 10:10:00", "갱신됨": True, "재시도초": 600})


def test_바로_갱신되면_한_번만_요청(갱신):
    갱신.답 = [성공]
    assert 갱신.mod.웹_갱신(갱신.url) == "성공"
    assert len(갱신.받은) == 1 and 갱신.시계.잔 == []


def test_막히면_재시도초만큼_기다렸다가_다시(갱신):
    갱신.답 = [막힘, 성공]
    assert 갱신.mod.웹_갱신(갱신.url) == "성공"
    assert len(갱신.받은) == 2 and 갱신.시계.잔 == [481]


def test_읽기_실패_503도_알려준_시간_뒤_다시(갱신):
    갱신.답 = [(503, {"detail": "x", "갱신됨": False, "재시도초": 600}), 성공]
    assert 갱신.mod.웹_갱신(갱신.url) == "성공"
    assert 갱신.시계.잔 == [601]


def test_계속_막히면_25분_안에_포기하고_실패(갱신):
    갱신.답 = [(200, {"갱신됨": False, "재시도초": 600})]
    assert 갱신.mod.웹_갱신(갱신.url).startswith("실패")
    assert len(갱신.받은) == 3 and sum(갱신.시계.잔) <= 25 * 60


def test_남은_시간이_없으면_기다리지_않고_한_번만(갱신):
    갱신.답 = [막힘]
    assert 갱신.mod.웹_갱신(갱신.url, -100).startswith("실패")
    assert len(갱신.받은) == 1 and 갱신.시계.잔 == []


def test_이전_버전_서버도_받아들임(갱신):
    갱신.답 = [(200, {"불러온시각": "2026-12-25 10:00:00", "보고기간": "x"})]
    assert 갱신.mod.웹_갱신(갱신.url) == "성공"


def test_JSON이_아닌_200은_성공으로_보지_않음(갱신):
    갱신.답 = [(200, b"<html>waking up</html>"), 성공]
    assert 갱신.mod.웹_갱신(갱신.url) == "성공"
    assert 갱신.시계.잔 == [60]


def test_주소가_틀리면_404_바로_실패(갱신):
    갱신.답 = [(404, {"detail": "Not Found"})]
    assert 갱신.mod.웹_갱신(갱신.url) == "실패 (HTTP 404)"
    assert len(갱신.받은) == 1


def test_접속_실패와_시간_초과는_몇_번만_다시(갱신, monkeypatch):
    횟수 = []

    def 시간초과(req, timeout):
        횟수.append(timeout)
        raise TimeoutError("timed out")
    monkeypatch.setattr(갱신.mod.urllib.request, "urlopen", 시간초과)
    assert 갱신.mod.웹_갱신(갱신.url).startswith("실패 (timed out")
    assert len(횟수) == 6 and 갱신.시계.잔 == [60] * 5


@pytest.mark.parametrize("답, 주소있음, 코드", [(성공, True, 0), ((404, {}), True, 1), (성공, False, 0)])
def test_웹_갱신_실패는_종료_코드에_반영(갱신, monkeypatch, tmp_path, 답, 주소있음, 코드):
    m = 갱신.mod
    갱신.답 = [답]
    monkeypatch.setattr(m, "WEB_RELOAD_URL", 갱신.url if 주소있음 else "")
    monkeypatch.setattr(m, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(m, "ML_DIR", "")
    monkeypatch.setattr(m, "값", lambda sql: 1)
    monkeypatch.setattr(m, "백업", lambda: "가짜 백업")
    monkeypatch.setattr(m, "실행", lambda cmd, cwd: 0)
    monkeypatch.setitem(sys.modules, "collect_buoy",
                        types.SimpleNamespace(run=lambda backup: {"새로": 0, "갱신": 0, "실패지점": 0}))
    monkeypatch.setattr(sys, "stdout", sys.stdout)            # main()이 바꾼 stdout을 테스트 뒤 되돌림
    try:
        assert m.main() == 코드
    finally:
        sys.stdout.f.close()
    assert len(갱신.받은) == (1 if 주소있음 else 0)
