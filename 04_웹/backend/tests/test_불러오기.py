"""DB 불러오기 테스트: 권역예측 × 가중치 결합, 반올림, 예측이 비었을 때, 조회 실패 전달.

실행: pytest -q   (04_웹/backend 폴더에서, DB 없이 돈다)
DB의 원래 뷰와 값이 같은지까지 확인하려면 환경변수 DB_EQUIV_TEST=1 을 두고 실행 (읽기만 함, 1분쯤 걸림)
"""
import datetime as dt
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "02_데이터수집")))

import 서비스로직 as L  # noqa: E402

예측열 = ["해수욕장ID", "권역명", "기준일", "예측기간", "권역급증확률", "가중치", "예측위험지수", "정렬지수"]


def 가짜자료(예측행):
    """조회 결과를 흉내 낸 표 (SQL 이름 → DataFrame)"""
    return {
        "해수욕장": pd.DataFrame([
            dict(해수욕장ID=i, 해수욕장명=n, 시도명="부산시", 시군명="가군", 권역명=g, 위도=35.0, 경도=129.0,
                 길이=100, 너비=10, 관측소ID=1, 관측소명="가", 관측소거리km=1.0)
            for i, n, g in [("B1", "하나", "부산"), ("B2", "둘", "부산"), ("B3", "셋", "제주")]]),
        "평년": pd.DataFrame(columns=["해수욕장ID", "월", "주차", "통합출현율"]),
        "가중치": pd.DataFrame([dict(해수욕장ID="B3", 가중치=1.0), dict(해수욕장ID="B1", 가중치=1.5),
                             dict(해수욕장ID="B2", 가중치=0.7771)]),
        "보고": pd.DataFrame([dict(권역명=g, 시작일=dt.date(y, 8, 7), 통합=v)
                            for g in ("부산", "제주") for y, v in ((2024, 60.0), (2025, 10.0))]),
        "예측": pd.DataFrame(예측행),
        "관측": pd.DataFrame([dict(관측소ID=1, 시작일=dt.date(2025, 8, 4), 수온=25.0)]),
    }


def 불러오기(monkeypatch, 예측행):
    자료 = 가짜자료(예측행)
    이름 = {sql: k for k, sql in L.SQL.items()}
    monkeypatch.setattr(L, "조회", lambda sql: 자료[이름[sql]])
    return L.전체_불러오기()


def 예측행(권역명, 급증확률, 예측기간=1):
    return dict(권역명=권역명, 기준일=dt.date(2025, 8, 8), 예측기간=예측기간, 급증확률=급증확률)


def test_권역예측에_해수욕장과_가중치가_붙는다(monkeypatch):
    p = 불러오기(monkeypatch, [예측행("부산", 0.8), 예측행("제주", 0.1234, 2)])["예측"]
    assert list(p.columns) == 예측열
    assert pd.api.types.is_datetime64_any_dtype(p["기준일"])
    값 = {r.해수욕장ID: (r.권역명, r.예측기간, r.권역급증확률, r.가중치, r.예측위험지수, r.정렬지수) for r in p.itertuples()}
    assert len(p) == 3
    assert 값 == {"B1": ("부산", 1, 0.8, 1.5, 1.0, 1.2),          # 1을 넘으면 예측위험지수만 1에서 자름
                 "B2": ("부산", 1, 0.8, 0.7771, 0.6217, 0.6217),
                 "B3": ("제주", 2, 0.1234, 1.0, 0.1234, 0.1234)}


@pytest.mark.parametrize("확률, 가중치, 기대", [
    (0.0001, 0.5, 0.0),        # 딱 반(0.00005)은 짝수 쪽으로: 0.0001이 아니라 0
    (0.0005, 0.5, 0.0002),     # 0.00025 → 0.0003이 아니라 0.0002
])
def test_반올림은_뷰와_같다(확률, 가중치, 기대):
    p = L.예측_결합(pd.DataFrame([예측행("부산", 확률)]),
                 pd.DataFrame([dict(해수욕장ID="B1", 권역명="부산")]),
                 pd.DataFrame([dict(해수욕장ID="B1", 가중치=가중치)]))
    assert p["정렬지수"].tolist() == [기대] == p["예측위험지수"].tolist()


def test_예측이_비어도_평년으로_동작한다(monkeypatch):
    D = 불러오기(monkeypatch, [])
    assert D["예측"].empty and list(D["예측"].columns) == 예측열
    표 = L.위험도서비스(D).예측표(dt.date(2025, 8, 9))
    assert len(표) == 3 * 3
    assert set(표["방식"]) == {"평년"}


def test_예측이_있으면_예측표가_모델값을_쓴다(monkeypatch):
    표 = L.위험도서비스(불러오기(monkeypatch, [예측행("부산", 0.8)])).예측표(dt.date(2025, 8, 9))
    r = 표[(표["해수욕장ID"] == "B1") & (표["예측기간"] == 1)].iloc[0]
    assert (r.방식, r.예측위험지수, r.정렬지수) == ("모델", 1.0, 1.2)
    assert (표["방식"] == "모델").sum() == 2          # 부산 두 곳의 1주 뒤만


def test_조회가_실패하면_예외가_올라온다(monkeypatch):
    def 실패(sql):
        raise RuntimeError("접속 실패")
    monkeypatch.setattr(L, "조회", 실패)
    with pytest.raises(RuntimeError, match="접속 실패"):
        L.전체_불러오기()


@pytest.mark.skipif(os.environ.get("DB_EQUIV_TEST") != "1", reason="DB_EQUIV_TEST=1 일 때만 실제 DB로 확인")
def test_원래_뷰와_값이_같다():
    D = L.전체_불러오기()
    보고 = L.조회("SELECT 권역명, 시작일, 통합 FROM v_학습데이터")
    예측 = L.조회("SELECT " + ", ".join(예측열) + " FROM v_해수욕장예측위험도")
    보고["시작일"], 예측["기준일"] = pd.to_datetime(보고["시작일"]), pd.to_datetime(예측["기준일"])
    for 새, 원래, 키 in [(D["보고"], 보고, ["권역명", "시작일", "통합"]),
                      (D["예측"], 예측, ["해수욕장ID", "기준일", "예측기간", "정렬지수"])]:
        assert len(새) > 0
        a, b = (x.sort_values(키).reset_index(drop=True) for x in (새, 원래))
        pd.testing.assert_frame_equal(a, b, check_exact=True)
