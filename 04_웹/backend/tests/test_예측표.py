"""예측표 계산 테스트: DB 없이 작은 가짜 자료로 돈다.

실행: pytest -q   (04_웹/backend 폴더에서)
"""
import datetime as dt
from types import SimpleNamespace

import pandas as pd
import pytest

import main  # noqa: E402  (02_데이터수집 폴더를 import 경로에 넣어 줌)
import 서비스로직 as L


def _자료():
    """해수욕장 4곳(권역 3개), 8월 3주 주간보고, 모델 예측 1건"""
    곳 = [("B1", "가", "남해"), ("B2", "나", "남해"), ("B3", "다", "동해"), ("B4", "라", "서해")]
    return {
        "해수욕장": pd.DataFrame([{"해수욕장ID": i, "해수욕장명": n, "시도명": "부산시", "시군명": "부산시",
                               "권역명": g} for i, n, g in 곳]),
        "가중치": pd.DataFrame({"해수욕장ID": ["B1", "B2", "B3"], "가중치": [1.5, 0.5, 1.0]}),   # B4는 없음 → 1.0
        "보고": pd.DataFrame(
            [("남해", "2021-08-14", 80.0), ("남해", "2022-08-14", 60.0), ("남해", "2023-08-14", 70.0),
             ("남해", "2024-08-14", 10.0),                       # 8월 3주 4건 중 3건 → 0.75
             ("동해", "2023-08-14", 90.0), ("동해", "2023-08-01", 0.0)],   # 칸에 1건뿐 → 8월 전체 2건 중 1건
            columns=["권역명", "시작일", "통합"]).assign(시작일=lambda d: pd.to_datetime(d["시작일"])),
        "예측": pd.DataFrame({"해수욕장ID": ["B1"], "권역명": ["남해"], "기준일": pd.to_datetime(["2025-08-04"]),
                            "예측기간": [1], "권역급증확률": [0.2], "가중치": [1.5],
                            "예측위험지수": [0.3], "정렬지수": [0.3]}),
    }


@pytest.fixture
def svc():
    return L.위험도서비스(_자료())


@pytest.fixture
def 서버(svc, monkeypatch):
    """가짜 자료를 넣은 main (서버 시작·DB 읽기 없음)"""
    monkeypatch.setitem(main._state, "svc", svc)
    monkeypatch.setitem(main._state, "예측", {})
    return main


def _행(표, 해수욕장ID, k):
    return 표[(표["해수욕장ID"] == 해수욕장ID) & (표["예측기간"] == k)].iloc[0]


# ---------------------------------------------------------------- 예측표 값
def test_평년_기준_값(svc):
    표 = svc.예측표(dt.date(2026, 8, 10))                       # 1주 뒤 = 8월 3주
    assert len(표) == 4 * 3 and set(표["방식"]) == {"평년"}
    a, b, c, d = (_행(표, i, 1) for i in ("B1", "B2", "B3", "B4"))
    assert (a.권역급증확률, a.정렬지수, a.예측위험지수) == (0.75, 1.125, 1.0)   # 상한 1
    assert (b.권역급증확률, b.예측위험지수) == (0.75, 0.375)                # 같은 권역은 확률이 같고 가중치만 다름
    assert a.근거 == b.근거 and "4건 중 대량출현 3건" in a.근거
    assert c.권역급증확률 == 0.5 and "8월 전체 보고 2건" in c.근거
    assert pd.isna(d.예측위험지수) and d.근거 == "이 시기 보고가 없음" and d.가중치 == 1.0


def test_예측기간마다_확률을_새로_계산(svc):
    표 = svc.예측표(dt.date(2026, 8, 10))                       # 1주 뒤 8월 3주, 4주 뒤 9월 1주
    assert _행(표, "B1", 1).권역급증확률 == 0.75
    assert pd.isna(_행(표, "B1", 4).권역급증확률)                  # 9월 보고 없음 → 8월 값이 새지 않음


def test_권역확률은_예측기간마다_권역당_한_번(svc, monkeypatch):
    부름, 원래 = [], svc.권역확률
    monkeypatch.setattr(svc, "권역확률", lambda *a: 부름.append(a) or 원래(*a))
    svc.예측표(dt.date(2026, 8, 10))
    assert len(부름) == 3 * 3 and len(set(부름)) == 3 * 3          # 권역 3개 × 1·2·4주


def test_최근_보고가_있으면_모델_예측(svc):
    표 = svc.예측표(dt.date(2025, 8, 10))
    a = _행(표, "B1", 1)
    assert a.방식 == "모델" and a.예측위험지수 == 0.3 and a.기준일 == pd.Timestamp("2025-08-04")
    assert _행(표, "B2", 1).방식 == "평년"


# ---------------------------------------------------------------- main.예측표 (날짜별 기억)
def test_같은_날짜는_한_번만_계산(서버):
    d = dt.date(2026, 8, 10)
    assert 서버.예측표(d) is 서버.예측표(d)


def test_60개가_넘으면_비우고도_값을_돌려줌(서버):
    d0 = dt.date(2026, 5, 1)
    for i in range(61):
        서버._state["예측"][d0 + dt.timedelta(days=i)] = pd.DataFrame()
    표 = 서버.예측표(dt.date(2026, 8, 10))
    assert len(표) == 12 and list(서버._state["예측"]) == [dt.date(2026, 8, 10)]


def test_저장_직후_다른_요청이_비워도_KeyError_없음(서버, monkeypatch):
    class 바로비움(dict):
        def __setitem__(self, k, v):
            super().__setitem__(k, v)
            self.clear()                                        # 다른 요청의 clear()가 끼어든 상황
    monkeypatch.setitem(서버._state, "예측", 바로비움())
    assert len(서버.예측표(dt.date(2026, 8, 10))) == 12
    assert 서버._state["예측"] == {}


# ---------------------------------------------------------------- 오늘 = 한국 날짜 (배포 서버는 UTC)
@pytest.fixture
def 시각(monkeypatch):
    """서비스로직이 보는 현재 시각을 UTC 기준으로 고정"""
    def 고정(*utc):
        지금 = dt.datetime(*utc, tzinfo=dt.timezone.utc)

        class 가짜시각(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return 지금.astimezone(tz) if tz else 지금.replace(tzinfo=None)
        monkeypatch.setattr(L, "dt", SimpleNamespace(datetime=가짜시각, date=dt.date, timedelta=dt.timedelta))
    return 고정


@pytest.mark.parametrize("utc, 한국날짜", [
    ((2026, 8, 9, 14, 59, 59), dt.date(2026, 8, 9)),            # 한국 23:59:59
    ((2026, 8, 9, 15, 0), dt.date(2026, 8, 10)),                # 한국 0시
    ((2026, 8, 9, 16, 0), dt.date(2026, 8, 10)),                # 한국 새벽 1시
    ((2026, 12, 31, 15, 0), dt.date(2027, 1, 1)),
])
def test_오늘은_한국_날짜(시각, utc, 한국날짜):
    시각(*utc)
    assert L.오늘() == 한국날짜


def test_날짜가_없으면_모든_곳이_한국_오늘(서버, 시각, monkeypatch):
    import ui_api
    from jellycast import chat, forecast
    시각(2026, 8, 9, 16, 0)
    d = dt.date(2026, 8, 10)
    assert 서버.날짜_읽기("") == d and ui_api._날짜("") == d
    assert 서버.날짜_읽기("2026-08-01") == dt.date(2026, 8, 1)     # 고른 날짜는 그대로

    받은날짜 = []
    monkeypatch.setitem(forecast._provider, "예측표", lambda x: 받은날짜.append(x) or 서버.예측표(x))
    assert len(forecast.beach_forecast("B1")) == 3
    assert forecast.safer_beaches(None, 1)
    assert 받은날짜 == [d, d]
    assert "[기준 날짜] 2026-08-10" in chat.build_prompt(chat.ChatRequest(message="다음 주 어때?"), [], [])


def test_상담봇_캐시도_한국_날짜로_나뉨(시각, monkeypatch):
    from fastapi.testclient import TestClient
    from jellycast import guard
    키들 = []
    monkeypatch.setattr(guard, "cache_get", lambda k: 키들.append(k) or {
        "answer": "기억한 답", "emergency": False, "forecast": [], "sources": []})
    시각(2026, 8, 9, 16, 0)
    r = TestClient(main.app).post("/api/chat", json={"message": "예방 수칙"})
    assert r.status_code == 200 and 키들[0][-1] == "2026-08-10"


def test_비시즌에도_상담봇이_예보와_시즌_자료를_받음(서버, svc, monkeypatch):
    """12월 말~4월 초: 1·2·4주 뒤가 모두 비시즌이면 위험지수 열이 NaN이 아니라 None이라 상담봇 조회가 통째로 실패했었다"""
    from jellycast import chat, forecast
    d = dt.date(2026, 12, 27)
    assert 서버.예측표(d)["예측위험지수"].map(lambda v: v is None).all()     # 문제가 생기는 조건 그대로
    monkeypatch.setitem(forecast._provider, "예측표", 서버.예측표)
    monkeypatch.setitem(forecast._provider, "svc", lambda: svc)
    monkeypatch.setattr(forecast, "season", lambda i: {"beach_name": "가", "peak": ["8월 3주 75.0%"]})
    행 = chat.collect_forecast(chat.ChatRequest(message="언제 위험해?", beach_id="B1", date=d))
    assert [(r["horizon_weeks"], r["risk_index"], r["risk_level"]) for r in 행] == [(k, None, "자료 없음") for k in (1, 2, 4)]
    assert "8월 3주" in chat.season_text(행)


# ---------------------------------------------------------------- 안내 문구: 왜 평년 기준 전망인지
def test_보고는_있는데_예측만_없으면_자료가_없다고_하지_않음(svc):
    import ui_api
    글 = " ".join(ui_api._평년안내(svc, "남해", dt.date(2024, 8, 20)))     # 8/14 보고 10%, 예측은 없음
    assert "아직 준비되지 않았습니다" in 글 and "2024.08.14" in 글 and "조사 자료가 없어" not in 글
    assert "대량출현 상태" in ui_api._평년안내(svc, "남해", dt.date(2022, 8, 20))[0]
    assert "조사 자료가 없어" in ui_api._평년안내(svc, "동해", dt.date(2024, 8, 20))[0]


# ---------------------------------------------------------------- 상담봇: 질문에 적은 것이 화면보다 먼저
@pytest.mark.parametrize("질문, 화면, 답", [
    ("해운대 4주 뒤에 안전한 곳", 1, 4), ("다음 주 어때?", 4, 1), ("다다음 주는?", 1, 2), ("1주일 뒤", 2, 1),
    ("여기 안전해?", 2, 2), ("8월 4주에 가도 돼?", 1, 1), ("12주 뒤는?", 1, 1), ("8월4주차 어때", 2, 2),
])
def test_기간은_질문이_먼저_없으면_화면(질문, 화면, 답):
    from jellycast import forecast
    assert forecast.guess_horizon(질문, default=화면) == 답


def test_추천_지역은_질문에_적은_해수욕장을_따름(monkeypatch):
    from jellycast import chat, forecast
    곳 = {"B1": ("해운대", "부산시"), "B2": ("화진", "경상북도"), "B3": ("광안리", "부산시")}
    행 = lambda i, k=1: {"beach_id": i, "beach_name": 곳[i][0], "sido": 곳[i][1], "horizon_weeks": k}
    부름 = []
    monkeypatch.setattr(forecast, "beaches", lambda: [{"beach_id": i, "beach_name": n, "sido": s} for i, (n, s) in 곳.items()])
    monkeypatch.setattr(forecast, "beach_forecast", lambda i, 날짜=None: [행(i)])
    monkeypatch.setattr(forecast, "safer_beaches", lambda 지역, k, limit=3, 날짜=None: 부름.append((지역, k)) or [])
    묻기 = lambda 글: [r["beach_id"] for r in chat.collect_forecast(chat.ChatRequest(message=글, beach_id="B2", horizon_weeks=1))]
    assert 묻기("해운대 4주 뒤에 안전한 곳") == ["B1", "B2"] and 부름[-1] == ("부산시", 4)
    assert set(묻기("해운대랑 광안리 중 어디가 나아?")) == {"B1", "B3"}
    assert 묻기("여기 괜찮아?") == ["B2"] and 부름[-1] == ("경상북도", 1)


# ---------------------------------------------------------------- 상위 10곳: 지수가 같으면 늘 해수욕장 목록 순서
def test_지수가_같으면_목록_순서를_지킴(svc):
    예측 = pd.DataFrame({"해수욕장ID": [f"X{i:03d}" for i in range(270)], "예측기간": 1, "예측위험지수": 1.0,
                       "정렬지수": [1.2 if i % 3 else 1.5 for i in range(270)]})
    svc.해수욕장 = pd.DataFrame({"해수욕장ID": 예측["해수욕장ID"], "해수욕장명": "", "시군명": ""})
    top = svc.상위(예측, 1, 100)
    assert list(top["해수욕장ID"]) == [f"X{i:03d}" for i in range(0, 270, 3)] + [f"X{i:03d}" for i in (1, 2, 4, 5, 7, 8, 10, 11, 13, 14)]
