"""피그마 시안 화면(frontend_ui)용 API: GET /api/ui/beaches, GET /api/ui/beaches/{id}

응답 모양은 화면 담당이 정한 API.md 그대로 (퍼센트는 0~100, 값 없으면 null).
숫자는 기존 화면(/api/map, /api/beach)과 같은 서비스로직 자료에서 만든다 → 두 화면·상담봇 숫자가 같다.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
from fastapi import APIRouter, HTTPException

from 서비스로직 import 없음, 오늘, 월_주차, 한글날짜

router = APIRouter()
_p = {"svc": None, "예측표": None}


def 연결(svc, 예측표):
    _p.update(svc=svc, 예측표=예측표)


def _날짜(s: str) -> dt.date:
    if not s:
        return 오늘()
    try:
        d = dt.date.fromisoformat(s)
        if not 1 < d.year < 9999:                    # 몇 주 앞뒤를 계산하다 날짜 범위를 넘으면 500 오류가 남
            raise ValueError
        return d
    except ValueError:
        raise HTTPException(400, "date는 YYYY-MM-DD 형식이어야 해요")


def _pct(v):
    """0~1 → 0~100 (소수 1자리), 없으면 None"""
    return None if 없음(v) else round(float(v) * 100, 1)


def _점(d) -> str:
    return "-" if d is None or 없음(d) else f"{d:%Y.%m.%d}"


def _지역(b) -> str:
    return f"{b.시도명} {b.시군명} · {b.권역명}권역"


@router.get("/beaches")
def list_beaches(date: str = ""):
    날짜 = _날짜(date)
    s = _p["svc"]()
    월, 주차 = 월_주차(날짜)
    평년 = s.지도색값(날짜, "평년 출현율", 1, None)
    p = _p["예측표"](날짜)
    예측 = {}
    for r in p.itertuples():
        예측.setdefault(r.해수욕장ID, {})[str(int(r.예측기간))] = _pct(r.예측위험지수)
    return {"date": 날짜.isoformat(), "week_label": f"{월}월 {주차}주",
            "beaches": [{"id": b.해수욕장ID, "name": b.해수욕장명, "region": _지역(b),
                         "lat": float(b.위도), "lng": float(b.경도),
                         "average_percent": _pct(평년.get(b.해수욕장ID)),
                         "forecast_percent": 예측.get(b.해수욕장ID, {})}
                        for b in s.해수욕장.itertuples()]}


def _평년안내(s, 권역: str, 날짜: dt.date) -> tuple[str, str]:
    """평년 기준 전망일 때 (메인 타이틀, 서브 텍스트): 왜 모델 예측이 없는지 + 그 권역의 최근 보고 날짜"""
    R = s.D["보고"]
    지난 = R[(R["권역명"] == 권역) & (R["시작일"] <= pd.Timestamp(날짜))]["시작일"]
    끝 = f" (최근 보고: {지난.max():%Y.%m.%d})" if not 지난.empty else ""
    대체 = "대신 과거 동일 시기의 평년 기준 전망을 제공합니다."
    # 최근 2주 안 보고가 통합 50% 이상(이미 대량출현) → 모델은 '새로 대량출현이 시작되는지'만 예측하므로 제외됨
    최근 = s.최근보고(날짜)
    최근 = 최근[최근["권역명"] == 권역]
    if not 최근.empty:
        r = 최근.loc[최근["시작일"].idxmax()]
        if not 없음(r["통합"]) and r["통합"] >= 50:
            return (f"현재 {권역} 권역은 대량출현 상태(출현율 50% 이상)로 신규 발생 예측에서 제외되었습니다.",
                    f"{대체} (최근 보고: {r['시작일']:%Y.%m.%d}, 출현율 {r['통합']:.1f}%)")
        if not 없음(r["통합"]):                                            # 보고는 있는데 예측 단계가 실패한 주
            return (f"현재 {권역} 권역은 최근 주간보고의 모델 예측이 아직 준비되지 않았습니다.",
                    f"{대체} (최근 보고: {r['시작일']:%Y.%m.%d}, 출현율 {r['통합']:.1f}%)")
    if pd.Timestamp(날짜) - R["시작일"].max() > pd.Timedelta(days=14):      # 아직 발표되지 않은 시기
        return ("선택한 날짜는 아직 주간보고가 발표되지 않은 시기입니다.", 대체)
    if 날짜.month not in (5, 6, 7, 8, 9):                                  # 비시즌 (10~4월)
        return (f"현재 {권역} 권역은 최근 2주간 조사 자료가 없어 예측에서 제외되었습니다.",
                f"가을·겨울철에는 현장 모니터링 응답이 줄어듭니다. {대체}{끝}")
    return (f"현재 {권역} 권역은 최근 2주간 조사 자료가 없어 예측에서 제외되었습니다.", f"{대체}{끝}")


@router.get("/beaches/{beach_id}")
def beach_detail(beach_id: str, date: str = ""):
    날짜 = _날짜(date)
    s = _p["svc"]()
    if beach_id not in s.B.index:
        raise HTTPException(404, f"해수욕장 {beach_id} 없음")
    예측 = _p["예측표"](날짜)
    d = s.상세(beach_id, 날짜, 예측)
    b = s.B.loc[beach_id]
    평 = d["평년"] or {}

    모델 = 예측[(예측["해수욕장ID"] == beach_id) & (예측["방식"] == "모델")]
    기준일 = None if 모델.empty else 모델["기준일"].iloc[0]

    rb, o = d["최근보고"], d["관측소"]
    곡선 = s.곡선(beach_id)
    data = [{"label": r.주차명, "total": _pct(r.통합출현율), "nomura": _pct(r.노무라),
             "moon": _pct(r.보름달), "other": _pct(r.기타)} for r in 곡선.itertuples()]
    idx = [i for i, r in enumerate(곡선.itertuples()) if r.월 == d["월"] and r.주차 == d["주차"]]

    return {
        "beach": {"id": beach_id, "name": d["이름"], "region": _지역(b),
                  "size": f"길이 {b.길이:,}m · 너비 {b.너비:,}m", "week_label": d["주차이름"],
                  "average_percent": _pct(평.get("통합")),
                  "species": [{"name": "노무라입깃(유해)", "value": _pct(평.get("노무라"))},
                              {"name": "보름달물", "value": _pct(평.get("보름달"))},
                              {"name": "기타", "value": _pct(평.get("기타"))}]},
        "forecast": {"items": [{"weeks": int(x["예측기간"]), "week": x["대상"], "percent": _pct(x["값"])}
                               for x in d["예측칸"]],
                     "report_date": _점(기준일) if 기준일 is not None else "평년 기준 전망"},
        "observation": {
            "report_date": _점(rb["시작일"]) if rb else "-",
            "region_name": d["권역명"],
            "region_rate": None if not rb or 없음(rb["통합"]) else round(float(rb["통합"]), 1),  # 주간보고 통합은 이미 %
            "station": f"{o['이름']} 부이",
            "station_distance": f"{o['거리km']:.1f}km",
            "avg_temp": "-" if 없음(o["평년수온"]) else f"{o['평년수온']:.1f}°C",
            "latest_label": "가장 최근 관측" if o["최근시작일"] is None else f"가장 최근 관측 ({o['최근시작일']:%Y-%m-%d} 주)",
            "latest_temp": "-" if 없음(o["최근수온"]) else f"수온 {o['최근수온']:.1f}°C"},
        "notice": dict(zip(("message", "model"),
                           (f"{한글날짜(기준일)} 주간보고를 넣은 모델 예측입니다.",
                            "로지스틱 회귀 모델로 1·2·4주 뒤 대량출현이 새로 시작될 가능성을 예측했습니다.")
                           if 기준일 is not None else _평년안내(s, d["권역명"], 날짜))),
        "season": {"data": data, "selected_index": idx[0] if idx else None, "is_example": False},
    }


@router.get("/top")
def top(date: str = "", k: int = 1):
    """k주 뒤 위험 지수 상위 10곳 (기존 화면 /api/top과 같은 계산)"""
    if k not in (1, 2, 4):
        raise HTTPException(400, "k는 1, 2, 4 중 하나예요")
    from 서비스로직 import 대상주
    날짜 = _날짜(date)
    s = _p["svc"]()
    t = s.상위(_p["예측표"](날짜), k)
    대상 = 대상주(날짜, k)
    return {"title": f"{k}주 뒤 위험 지수 상위 10곳", "week": f"{대상['이름']} ({대상['범위']})",
            "items": [] if t.empty else [
                {"id": r.해수욕장ID, "name": r.해수욕장명, "region": f"{r.시군명} · {r.권역명}권역",
                 "percent": _pct(r.예측위험지수), "label": r.표시,
                 "method": "모델 예측" if r.방식 == "모델" else "평년 기준 전망"} for r in t.itertuples()]}
