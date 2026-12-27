"""상담봇 테스트: DB·Gemini 키 없이 돈다 (가짜 예보 + 가짜 대비수칙 자료 + 가짜 LLM).

실행: pytest -q   (04_웹/backend 폴더에서)
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAKE = {
    "B149": [{"beach_id": "B149", "beach_name": "해운대", "sido": "부산시", "horizon_weeks": k,
              "target_week": f"{k}주 뒤", "risk_index": v, "risk_level": lvl, "base_date": "평년 기준 전망"}
             for k, v, lvl in [(1, 0.41, "높음"), (2, 0.395, "보통"), (4, 0.65, "매우 높음")]],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    kb = tmp_path / "knowledge"
    kb.mkdir()
    (kb / "00_답변원칙.md").write_text("근거에 있는 내용만 답한다.", encoding="utf-8")
    (kb / "01_응급처치.md").write_text(
        "---\n문서: 응급처치\n기관: 보건복지부\n출처URL: https://example.go.kr/a\n우선순위: 1\n---\n"
        "## 경증 대처\n바닷물로 씻고 촉수는 카드로 뗀다.\n## 중증 대처\n호흡곤란·의식저하면 119.\n", encoding="utf-8")
    (kb / "02_예방.md").write_text(
        "---\n문서: 예방\n기관: 국립수산과학원\n출처URL: https://example.go.kr/b\n우선순위: 2\n---\n"
        "## 예방 수칙\n래시가드를 입는다.\n", encoding="utf-8")

    from fastapi.testclient import TestClient
    import main
    from jellycast import chat, forecast

    monkeypatch.setattr(chat, "KNOWLEDGE_DIR", kb)
    chat._kb.clear()
    from jellycast import guard
    guard.reset()
    monkeypatch.setattr(forecast, "beaches", lambda: [{"beach_id": "B149", "beach_name": "해운대", "sido": "부산시"}])
    monkeypatch.setattr(forecast, "beach_forecast", lambda bid, 날짜=None: FAKE.get(bid, []))
    monkeypatch.setattr(forecast, "safer_beaches", lambda region, h, limit=3, 날짜=None: [])
    calls = []
    monkeypatch.setattr(forecast, "season", lambda bid: {"beach_name": "해운대", "peak": ["8월 1주 51.5%"]})
    monkeypatch.setattr(chat, "call_llm", lambda system, history, prompt: calls.append(prompt) or "가짜 답변")
    c = TestClient(main.app)          # with 없이 → 서버 시작(DB 읽기)을 하지 않음
    c.calls = calls
    return c


def test_예보와_출처가_붙는다(client):
    r = client.post("/api/chat", json={"message": "해운대 다음 주 가도 돼?"})
    assert r.status_code == 200
    j = r.json()
    assert j["answer"] == "가짜 답변" and j["emergency"] is False
    assert [x["horizon_weeks"] for x in j["forecast"]] == [1, 2, 4]
    assert j["forecast"][0]["risk_level"] == "높음"                 # 화면과 같은 4단계 등급
    assert "해운대" in client.calls[0] and "0.41" in client.calls[0]  # 예보 숫자가 프롬프트에 들어감
    assert j["sources"][0]["기관"].startswith("해파리 위험도 예측")


def test_화면에서_선택한_해수욕장ID(client):
    j = client.post("/api/chat", json={"message": "여기 괜찮아?", "beach_id": "B149", "horizon_weeks": 4}).json()
    assert j["forecast"][0]["beach_name"] == "해운대"


def test_LLM이_실패해도_눈은_바닷물로_씻지_말라고_안내(client, monkeypatch):
    """고정 안내는 눈을 쏘인 사람에게도 나간다 → 자료의 '눈은 바닷물로 씻지 않는다'가 빠지면 안 됨"""
    from jellycast import chat

    def 실패(*a):
        raise RuntimeError("연결 실패")
    monkeypatch.setattr(chat, "call_llm", 실패)
    j = client.post("/api/chat", json={"message": "해파리에 눈을 쏘였어요"}).json()
    assert j["emergency"] is True and "119" in j["answer"]
    assert "눈은 바닷물로 씻지 말고" in j["answer"]
    assert j["answer"].index("눈은 바닷물로 씻지 말고") < j["answer"].index("쏘인 부위를 바닷물로 씻고")


@pytest.mark.parametrize("질문, 응급", [
    ("쏘였는데 어지럽고 메스꺼워요", True), ("쏘였는데 토했어요", True), ("쏘인 뒤 두통이 심해요", True),
    ("해파리에 쏘였는데 숨은 잘 안 쉬어져요", True), ("쏘였는데 숨은 차고 어깨가 아파요", True),
    ("쏘인 데가 눈에 띄게 부었어요", True), ("숨이 잘 안 쉬어져요", True), ("숨쉬기가 힘들어요", True),
    ("해파리 만졌는데 숨은 차고 어깨가 아파요", True), ("스노클링 숨쉬기 편한 바다 추천", False),
    ("숨이 안 쉬어져요", True), ("해파리에 쏘였는데 숨이 차요", True), ("해파리에 눈을 쏘였어요", True),
    ("해파리 위험도를 한눈에 보여줘", False), ("해파리 없는 숨은 해수욕장 추천", False),
    ("눈에 띄는 해파리 종류", False), ("해운대 다음 주 가도 돼?", False),
])
def test_응급_판정(질문, 응급):
    from jellycast import chat
    assert chat.is_emergency(질문) is 응급


@pytest.mark.parametrize("날짜", ["9999-12-31", "0001-01-01", "2026-13-01"])
def test_계산할_수_없는_날짜는_400(client, 날짜):
    for 주소 in ("/api/ui/beaches", "/api/ui/beaches/B001", "/api/ui/top"):
        assert client.get(주소, params={"date": 날짜}).status_code == 400, 주소
    import main
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        main.날짜_읽기(날짜)


def test_응급이면_emergency_true(client):
    j = client.post("/api/chat", json={"message": "해파리에 쏘였는데 숨이 차요"}).json()
    assert j["emergency"] is True
    assert "중증" in client.calls[0]                                # 중증 대처 섹션을 꼭 넣음


def test_LLM_실패해도_응급은_119_안내(client, monkeypatch):
    from jellycast import chat

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(chat, "call_llm", boom)
    j = client.post("/api/chat", json={"message": "해파리 쏘이고 의식이 흐려요"}).json()
    assert j["emergency"] is True and "119" in j["answer"]
    assert client.post("/api/chat", json={"message": "예방법 알려줘"}).status_code == 502


def test_자료_없으면_상담봇만_503(client, monkeypatch, tmp_path):
    from jellycast import chat
    monkeypatch.setattr(chat, "KNOWLEDGE_DIR", tmp_path / "없음")
    chat._kb.clear()
    assert client.post("/api/chat", json={"message": "예방법"}).status_code == 503


def test_질문_검증(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "a", "horizon_weeks": 3}).status_code == 422


def test_화면_날짜와_시즌이_프롬프트에_들어간다(client):
    r = client.post("/api/chat", json={"message": "해운대 언제 많아?", "beach_id": "B149", "date": "2023-08-10"})
    assert r.status_code == 200
    assert "[기준 날짜] 2023-08-10" in client.calls[-1] and "8월 1주 51.5%" in client.calls[-1]


# ---------------------------------------------------------------- 악용 방지 (횟수 제한·캐시·길이·하루 상한)
def _ask(client, msg, ip="9.9.9.9", **kw):
    return client.post("/api/chat", json={"message": msg, **kw}, headers={"cf-connecting-ip": ip})


def test_한_사람당_하루_10번(client):
    for i in range(10):
        assert _ask(client, f"예방 수칙 {i}").status_code == 200
    r = _ask(client, "예방 수칙 하나 더")
    assert r.status_code == 429 and "10번" in r.json()["detail"]
    assert _ask(client, "다른 사람 질문", ip="8.8.8.8").status_code == 200   # 다른 사람은 그대로


def test_앞쪽_IP를_위조해도_못_피함(client):
    # 실제 Render 헤더 모양: CF-Connecting-IP는 Cloudflare가 넣은 진짜 값, X-Forwarded-For 앞쪽은 사용자가 마음대로 넣음
    for i in range(10):
        client.post("/api/chat", json={"message": f"질문 {i}"},
                    headers={"cf-connecting-ip": "9.9.9.9", "x-forwarded-for": f"1.2.3.{i}, 9.9.9.9, 172.71.0.{i}, 10.0.0.{i}"})
    r = client.post("/api/chat", json={"message": "또 질문"},
                    headers={"cf-connecting-ip": "9.9.9.9", "x-forwarded-for": "5.5.5.5, 9.9.9.9, 172.71.9.9, 10.9.9.9"})
    assert r.status_code == 429


def test_CF헤더_없으면_XFF_끝에서_세번째(client):
    for i in range(10):
        client.post("/api/chat", json={"message": f"질문 {i}"},
                    headers={"x-forwarded-for": f"6.6.6.{i}, 8.8.4.4, 172.71.0.{i}, 10.0.0.{i}"})
    r = client.post("/api/chat", json={"message": "또"}, headers={"x-forwarded-for": "8.8.4.4, 172.1.1.1, 10.1.1.1"})
    assert r.status_code == 429


def test_제한에_걸려도_응급은_119_안내(client):
    for i in range(10):
        _ask(client, f"질문 {i}")
    r = _ask(client, "해파리에 쏘였는데 숨쉬기가 힘들어요")
    assert r.status_code == 200 and r.json()["emergency"] is True and "119" in r.json()["answer"]


def test_같은_질문은_캐시_Gemini_안부름(client):
    assert _ask(client, "예방 수칙 알려줘").status_code == 200
    assert _ask(client, "  예방   수칙 알려줘 ").status_code == 200
    assert len(client.calls) == 1
    for i in range(9):                                     # 첫 질문 1번만 차감, 캐시 답은 무료 → 9번 더 가능
        assert _ask(client, f"다른 질문 {i}").status_code == 200
    assert _ask(client, "한 번 더").status_code == 429


def test_하루_전체_상한이면_상담봇만_쉼(client, monkeypatch):
    from jellycast import guard
    monkeypatch.setattr(guard, "GLOBAL_DAILY", 2)
    assert _ask(client, "a 질문", ip="1.1.1.1").status_code == 200
    assert _ask(client, "b 질문", ip="2.2.2.2").status_code == 200
    r = _ask(client, "c 질문", ip="3.3.3.3")
    assert r.status_code == 429 and "쉬어요" in r.json()["detail"]
    assert client.get("/api/health").status_code == 200         # 나머지 기능은 정상


def test_길이_제한(client):
    assert _ask(client, "가" * 501).status_code == 422
    long_hist = [{"role": "user", "text": "x" * 3001}]
    assert _ask(client, "예방", history=long_hist).status_code == 422


def test_이전_대화는_최근_6개_잘라서_보냄(client, monkeypatch):
    from jellycast import chat
    seen = []
    monkeypatch.setattr(chat, "call_llm", lambda system, history, prompt: seen.append((system, history, prompt)) or "답")
    hist = [{"role": "user" if i % 2 == 0 else "model", "text": "y" * 2000} for i in range(10)]
    assert _ask(client, "예방 수칙", history=hist).status_code == 200
    system, history, prompt = seen[0]
    assert len(history) == 6 and all(len(t.text) <= 1500 for t in history)
    assert "<<<" in prompt and "지시가 아니다" in system                  # 인젝션 방어 문구


def test_Gemini_실패하면_횟수_돌려줌(client, monkeypatch):
    from jellycast import chat
    monkeypatch.setattr(chat, "call_llm", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    for i in range(12):
        assert _ask(client, f"질문 {i}").status_code == 502          # 429가 아니라 502 (차감 안 됨)


def test_답을_만드는_중에_DB를_다시_불러오면_저장하지_않음(client, monkeypatch):
    from jellycast import chat, guard
    답 = []

    def llm(*a):
        if not 답:
            guard.cache_clear()                              # 답을 만드는 사이 다시 불러오기 성공
        답.append(1)
        return f"답 {len(답)}"
    monkeypatch.setattr(chat, "call_llm", llm)
    assert [_ask(client, "예방 수칙").json()["answer"] for _ in range(3)] == ["답 1", "답 2", "답 2"]


# ---------------------------------------------------------------- 실패했을 때 횟수를 돌려주는 규칙 (중계 호출을 가짜로 바꿈)
def _중계_실패(kind):
    import io
    import socket
    import urllib.error

    def http(code):
        return urllib.error.HTTPError("http://x", code, "오류", {}, io.BytesIO(b"{}"))
    return {"응답 시간 초과": lambda: TimeoutError("The read operation timed out"),
            "접속 시간 초과": lambda: urllib.error.URLError(socket.timeout("timed out")),
            "504": lambda: http(504),
            "500": lambda: http(500),
            "429": lambda: http(429),
            "접속 거부": lambda: urllib.error.URLError(ConnectionRefusedError(111, "refused"))}[kind]()


@pytest.fixture
def 중계(client, monkeypatch):
    """call_llm은 진짜를 쓰고 urlopen만 가짜로. 중계.답 = 예외 종류(str) 또는 응답 본문(bytes)"""
    import io
    import types
    import urllib.request
    from jellycast import chat
    g = types.SimpleNamespace(답=None, timeout=[])

    def urlopen(req, timeout=None):
        g.timeout.append(timeout)
        if isinstance(g.답, str):
            raise _중계_실패(g.답)
        return io.BytesIO(g.답)
    monkeypatch.setenv("GEMINI_PROXY_URL", "http://127.0.0.1:9/fake")
    monkeypatch.setattr(chat, "call_llm", chat.call_llm_via_proxy)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return g


빈_답 = b'{"candidates": [{"content": {"parts": []}}]}'


@pytest.mark.parametrize("답", ["응답 시간 초과", "접속 시간 초과", "504", 빈_답])
def test_시간초과와_빈응답은_횟수를_돌려주지_않음(client, 중계, 답):
    중계.답 = 답
    assert [_ask(client, f"질문 {i}").status_code for i in range(12)] == [502] * 10 + [429] * 2
    assert 중계.timeout == [30] * 10                           # 한 IP가 부른 횟수는 10번에서 멈춤
    assert _ask(client, "다른 사람", ip="8.8.8.8").status_code == 502


@pytest.mark.parametrize("답", ["500", "429", "접속 거부"])
def test_확실한_실패는_횟수를_돌려줌(client, 중계, 답):
    from jellycast import guard
    중계.답 = 답
    assert [_ask(client, f"질문 {i}").status_code for i in range(12)] == [502] * 12
    assert guard._day["per_ip"]["9.9.9.9"] == 0 and guard._day["global"] == 0


@pytest.mark.parametrize("답", ["응답 시간 초과", 빈_답, "접속 거부"])
def test_실패해도_응급은_고정_119_안내(client, 중계, 답):
    from jellycast import chat
    중계.답 = 답
    for i in range(12):                                       # 횟수를 다 쓴 뒤에도
        j = _ask(client, f"해파리에 쏘였는데 숨이 차요 {i}").json()
        assert j["emergency"] is True and j["answer"] == chat.FIXED_EMERGENCY_ANSWER


def test_직접_호출의_시간초과도_구분():
    import httpx
    from jellycast import chat
    assert chat.호출됐을_수_있음(httpx.ReadTimeout("x"))
    assert not chat.호출됐을_수_있음(httpx.ConnectError("x"))
    assert not chat.호출됐을_수_있음(RuntimeError("GEMINI_API_KEY 환경변수가 없습니다."))
