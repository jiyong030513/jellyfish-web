"""수집·주간 갱신이 자료를 지우거나 실패를 숨기지 않는지 확인: DB·인터넷 없이 돈다.

실행: pytest -q   (04_웹/backend 폴더에서)
"""
import datetime as dt
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "02_데이터수집"))

import collect_buoy as cb
import update_all

지점 = 22103
주1, 주2 = dt.date(2026, 12, 14), dt.date(2026, 12, 21)


# ---------------------------------------------------------------- 부이: 빈 응답이 저장된 값을 지우지 않음
@pytest.fixture
def 부이(monkeypatch, tmp_path):
    """주1은 DB에 이미 있고 주2는 없음. 응답을 바꿔 가며 run()을 돌리고 적재된 표를 돌려준다"""
    저장 = []
    monkeypatch.setattr(cb, "접속_확인", lambda: None)
    monkeypatch.setattr(cb, "OUT", str(tmp_path))
    monkeypatch.setattr(cb, "기존_관측", lambda: ({지점: 주1}, 10, {(지점, 주1): "W00010"}))
    monkeypatch.setattr(cb, "적재", lambda W, *a: 저장.append(W) or (len(W), 0))

    def 실행(raw):
        monkeypatch.setattr(cb, "시간자료", lambda *a: raw)
        cb.run(end=dt.date(2026, 12, 27), stations=[지점], backup=False)
        return 저장[-1] if 저장 else None
    return 실행


def 원본(시작, 끝):
    tm = pd.date_range(시작, 끝, freq="h").strftime("%Y%m%d%H%M")
    return pd.DataFrame({c: (tm if c == "TM" else "10.0") for c in cb.열}, columns=cb.열)


def test_빈_응답이면_저장된_주는_그대로_둠(부이):
    W = 부이(pd.DataFrame(columns=cb.열))
    assert 주1 not in set(W["시작일"])                              # 저장된 값을 NULL로 덮지 않음
    assert set(W["시작일"]) == {주2}                               # 새 주는 예전처럼 빈 행으로 추가


def test_값이_있으면_저장된_주도_다시_계산(부이):
    W = 부이(원본("2026-12-14", "2026-12-27 23:00"))
    assert set(W["시작일"]) == {주1, 주2} and (W["수온"] == 10.0).all()


def test_다음_시작점은_값이_있는_마지막_주(monkeypatch):
    """빈 주를 건너뛰고 시작하면 그 주가 영구히 빈다"""
    문장 = []

    class 가짜:
        def cursor(self): return self
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, *a): 문장.append(sql)
        def fetchall(self): return []
        def fetchone(self): return (0,)
        def close(self): pass
    monkeypatch.setattr(cb.pymysql, "connect", lambda **k: 가짜())
    cb.기존_관측()
    assert "IS NOT NULL" in 문장[0] and all(c in 문장[0] for c in cb.DB열)


# ---------------------------------------------------------------- 주간보고: 최근 보고를 못 읽으면 알림
@pytest.mark.parametrize("등록일, 결과, 알림", [
    ("2026-08-10", "건너뜀: 표에서 권역을 5개만 찾음", True),
    ("20260810", "건너뜀: PDF가 아님 (hwp 등)", True),
    ("", "건너뜀: 첨부파일 없음", True),                             # 등록일을 모르면 알리는 쪽
    ("2025-07-10", "건너뜀: 표에서 권역을 5개만 찾음", False),          # 예전부터 못 읽던 보고
    ("2026-08-10", "건너뜀: 이미 DB에 있음", False),
    ("2026-08-10", "건너뜀: 같은 조사기간(2026-08-03) 보고가 이미 있음", False),
    ("2026-08-10", "성공", False),
])
def test_최근_못읽은_보고만_알림(등록일, 결과, 알림):
    cr = pytest.importorskip("collect_reports")
    로그 = [{"보고코드": "x", "제목": "주간보고", "등록일": 등록일, "결과": 결과}]
    assert bool(cr.최근_못읽음(로그, dt.date(2026, 8, 14))) is 알림


# ---------------------------------------------------------------- 갱신: 해파리 단계 뒤 DB가 끊겨도 계속
def test_해파리_단계에서_DB가_끊겨도_부이와_예측은_진행(monkeypatch, tmp_path, capsys):
    부름 = []

    def 값(sql):
        부름.append(sql)
        if len(부름) == 1:
            return 100                                             # 시작할 때만 접속됨
        raise ConnectionError("DB 끊김")
    monkeypatch.setattr(update_all, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(update_all, "값", 값)
    monkeypatch.setattr(update_all, "백업", lambda: "백업.sql")
    monkeypatch.setattr(update_all, "실행", lambda cmd, cwd: 부름.append(os.path.basename(cmd[1])) or 0)
    monkeypatch.setattr(update_all, "ML_DIR", str(tmp_path))
    monkeypatch.setattr(update_all, "WEB_RELOAD_URL", "")
    (tmp_path / update_all.ML_SCRIPT).write_text("")
    monkeypatch.setattr(cb, "run", lambda **k: 부름.append("부이") or {"새로": 1, "갱신": 0, "실패지점": 0})
    monkeypatch.setattr(sys, "stdout", sys.stdout)                  # main()이 바꾼 출력을 끝나면 되돌림
    assert update_all.main() == 1                                   # 실패는 실패로 알림
    assert "부이" in 부름 and update_all.ML_SCRIPT in 부름
    assert "확인 못 함" in capsys.readouterr().out


# ---------------------------------------------------------------- 인증키가 로그·CSV에 남지 않음
@pytest.mark.parametrize("키", ["abcDEF123_xyz", "a+b/c=="])
def test_요청이_실패해도_인증키를_남기지_않음(monkeypatch, tmp_path, 키):
    import db
    monkeypatch.setattr(db, "KMA_KEY", 키)
    monkeypatch.setattr(cb, "KMA_KEY", 키)
    monkeypatch.setattr(cb.time, "sleep", lambda s: None)
    monkeypatch.setattr(cb, "접속_확인", lambda: None)
    monkeypatch.setattr(cb, "OUT", str(tmp_path))
    monkeypatch.setattr(cb, "RAW", str(tmp_path / "raw"))
    monkeypatch.setattr(cb, "기존_관측", lambda: ({}, 0, {}))

    def 거절(url, params=None, timeout=None):
        r = cb.requests.Response()
        r.status_code, r.reason = 403, "Forbidden"
        r.url = cb.requests.Request("GET", url, params=params).prepare().url
        return r
    monkeypatch.setattr(cb.requests, "get", 거절)
    assert cb.run(end=dt.date(2026, 1, 11), stations=[지점], backup=False)["실패지점"] == 1
    글 = (tmp_path / "수집로그.csv").read_text(encoding="utf-8-sig")
    assert "403" in 글 and "authKey=***" in 글


def test_주간보고_요청이_실패해도_인증키를_남기지_않음(monkeypatch):
    cr = pytest.importorskip("collect_reports")
    import db
    monkeypatch.setattr(db, "NIFS_KEY", "비밀키abc")

    def 실패(*a, params=None, **k):
        raise cr.requests.ConnectionError("url: /api?key=" + db.quote_plus(params["key"]))
    monkeypatch.setattr(cr.requests, "get", 실패)
    with pytest.raises(RuntimeError) as e:
        cr.api({"key": "비밀키abc"})
    assert "key=***" in str(e.value)


# ---------------------------------------------------------------- 주 중간 날짜를 줘도 온전한 주로 계산
def test_주_중간_날짜는_주_단위로_넓힘(monkeypatch, tmp_path):
    받은 = []
    monkeypatch.setattr(cb, "접속_확인", lambda: None)
    monkeypatch.setattr(cb, "OUT", str(tmp_path))
    monkeypatch.setattr(cb, "기존_관측", lambda: ({}, 0, {}))
    monkeypatch.setattr(cb, "시간자료", lambda stn, s, e, 로그: 받은.append((s, e)) or 원본(s, f"{e} 23:00"))
    cb.run(dry_run=True, start=dt.date(2026, 11, 18), end=dt.date(2026, 11, 24), stations=[지점])
    assert 받은 == [(dt.date(2026, 11, 16), dt.date(2026, 11, 29))]
    W = pd.read_csv(tmp_path / "05_관측자료_추가.csv", encoding="utf-8-sig")
    assert list(W["시간자료수"]) == [168, 168]
    assert cb.주_끝(dt.date(2026, 12, 29)) == dt.date(2026, 12, 31)    # 연도를 넘지 않음


def test_보고_목록이_비면_실패로_끝남(monkeypatch, tmp_path, capsys):
    cr = pytest.importorskip("collect_reports")

    class 가짜:
        def cursor(self): return self
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): pass
        def fetchall(self): return []
        def close(self): pass
    monkeypatch.setattr(cr, "PDF_DIR", str(tmp_path))
    monkeypatch.setattr(cr.pymysql, "connect", lambda **k: 가짜())
    monkeypatch.setattr(cr, "api", lambda p: {"header": {"resultCode": "00"}, "body": {}})
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    assert cr.main() == 1 and "비어 있어요" in capsys.readouterr().out
