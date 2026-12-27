"""부이 원본 재사용 테스트: DB·기상청 접속 없이 돈다 (가짜 요청 + 임시 폴더 + 고정한 오늘 날짜).

실행: pytest -q   (04_웹/backend 폴더에서)
"""
import datetime as dt
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "02_데이터수집"))

import collect_buoy as cb

지점 = 22103
십일월 = (dt.date(2026, 11, 1), dt.date(2026, 11, 30))


def 원본(시작, 끝):
    """시작~끝(datetime) 30분 간격 원본"""
    tm = pd.date_range(시작, 끝, freq="30min").strftime("%Y%m%d%H%M")
    return pd.DataFrame({c: (tm if c == "TM" else "1.0") for c in cb.열}, columns=cb.열)


@pytest.fixture
def 환경(tmp_path, monkeypatch):
    """오늘 = 2026-12-04, 기상청에는 11월 전체(11/30 23:30까지)가 있음. 저장(df, 받은날)로 저장 파일을 만든다"""
    class 날짜(dt.date):
        오늘 = dt.date(2026, 12, 4)

        @classmethod
        def today(cls):
            return cls.오늘

    class 환경:
        path = str(tmp_path / f"{지점}_202611.csv")
        요청 = []
        응답 = 원본("2026-11-01", "2026-11-30 23:30")

        @staticmethod
        def 저장(df, 받은날):
            df.to_csv(환경.path, index=False, encoding="utf-8-sig")
            환경.받은시각(받은날)

        @staticmethod
        def 받은시각(받은날):
            t = dt.datetime.fromisoformat(받은날).timestamp()
            os.utime(환경.path, (t, t))

        @staticmethod
        def 실행(기간=십일월):
            로그 = []
            return cb.시간자료(지점, *기간, 로그), 로그[0]["결과"]

    def 가짜요청(stn, s, e):
        환경.요청.append((stn, s, e))
        return 환경.응답

    monkeypatch.setattr(cb.dt, "date", 날짜)
    monkeypatch.setattr(cb, "RAW", str(tmp_path))
    monkeypatch.setattr(cb, "요청", 가짜요청)
    monkeypatch.setattr(cb.time, "sleep", lambda s: None)
    return 환경


def test_달_중간에_받은_파일은_다시_받는다(환경):
    환경.저장(원본("2026-11-01", "2026-11-19 16:30"), "2026-11-19 16:37")
    df, 결과 = 환경.실행()
    assert 결과 == "받음" and df["TM"].max() == "202611302330"
    assert 환경.요청 == [(지점, dt.date(2026, 11, 1), dt.date(2026, 11, 30))]      # 한 달 전체를 요청
    assert pd.read_csv(환경.path, dtype=str)["TM"].max() == "202611302330"          # 저장 파일도 바뀜
    assert not os.path.exists(환경.path + ".tmp")

    W = cb.주간집계(cb.정리(df), 지점, [dt.date(2026, 11, 16), dt.date(2026, 11, 23)])
    assert list(W["시간자료수"]) == [168, 168] and W["수온"].notna().all()


def test_월말까지_있는_파일은_순서가_섞여도_재사용한다(환경):
    환경.저장(환경.응답.iloc[::-1], "2026-12-01 00:10")
    assert 환경.실행()[1] == "저장 파일 사용" and 환경.요청 == []


def test_월말_실제_결측은_한_번만_다시_받는다(환경):
    환경.응답 = 원본("2026-11-01", "2026-11-25 08:00")                              # 부이 고장: 다시 받아도 월말이 없음
    환경.저장(환경.응답, "2026-11-27 10:00")
    assert 환경.실행()[1] == "받음"
    환경.받은시각("2026-12-04 10:40")                                               # 방금 받은 시각 (오늘을 고정했으므로 맞춰 둠)
    assert 환경.실행()[1] == "저장 파일 사용"
    assert len(환경.요청) == 1


@pytest.mark.parametrize("받은날, 결과", [("2026-12-01 09:00", "받음"), ("2026-12-02 09:00", "저장 파일 사용")])
def test_받은날_경계(환경, 받은날, 결과):
    환경.저장(원본("2026-11-01", "2026-11-25 08:00"), 받은날)
    assert 환경.실행()[1] == 결과


@pytest.mark.parametrize("내용", [b"", b"abc\n1\n"])
def test_깨진_파일은_다시_받는다(환경, 내용):
    with open(환경.path, "wb") as f:
        f.write(내용)
    assert 환경.실행()[1] == "받음"


def test_저장하다_끊겨도_기존_파일은_그대로(환경, monkeypatch):
    환경.저장(원본("2026-11-01", "2026-11-19 16:30"), "2026-11-19 16:37")
    전 = open(환경.path, "rb").read()

    def 끊김(self, path, **k):
        with open(path, "w") as f:
            f.write("TM,ST")
        raise OSError("디스크 부족")

    monkeypatch.setattr(pd.DataFrame, "to_csv", 끊김)
    with pytest.raises(OSError):
        환경.실행()
    assert open(환경.path, "rb").read() == 전


def test_진행_중인_달은_늘_다시_받는다(환경):
    환경.저장(환경.응답, "2026-12-04 09:00")
    cb.dt.date.오늘 = dt.date(2026, 12, 1)
    assert 환경.실행()[1] == "받음"
