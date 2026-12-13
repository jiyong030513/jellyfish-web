"""상담봇 악용 방지: IP별 하루 횟수 제한 + 전체 하루 상한 + 같은 질문 캐시

Render 무료 플랜은 서버 1대·프로세스 1개라 메모리에 세면 충분하다.
(서버가 재시작되면 숫자가 0으로 돌아가지만, 재시작은 드물고 그래도 하루 상한이 다시 막아 준다.)
숫자는 Render 환경변수로 바꿀 수 있다: CHAT_PER_IP_DAILY, CHAT_GLOBAL_DAILY, CHAT_CACHE_SECONDS
"""
from __future__ import annotations

import datetime as dt
import os
import threading
import time
from collections import OrderedDict

PER_IP_DAILY = int(os.environ.get("CHAT_PER_IP_DAILY", "10"))      # 한 사람(IP)당 하루 질문 수
GLOBAL_DAILY = int(os.environ.get("CHAT_GLOBAL_DAILY", "300"))     # 서버 전체 하루 Gemini 호출 수
CACHE_SECONDS = int(os.environ.get("CHAT_CACHE_SECONDS", "3600"))  # 같은 질문 답을 기억하는 시간
CACHE_MAX = 500

LIMIT_PER_IP_MSG = (f"상담봇은 한 분당 하루 {PER_IP_DAILY}번까지 이용할 수 있어요. 내일 다시 찾아 주세요. "
                    "응급 상황이면 바로 119에 신고하세요.")
LIMIT_GLOBAL_MSG = ("오늘은 이용량이 많아 상담봇이 잠시 쉬어요. 지도와 위험도 예보는 그대로 이용할 수 있어요. "
                    "응급 상황이면 바로 119에 신고하세요.")

KST = dt.timezone(dt.timedelta(hours=9))
_lock = threading.Lock()
_day = {"date": None, "per_ip": {}, "global": 0}
_cache: OrderedDict[tuple, tuple[float, dict]] = OrderedDict()


def client_ip(request) -> str:
    """Render는 X-Forwarded-For 끝에 실제 접속 IP를 덧붙인다 → 맨 끝 값을 쓴다.
    (맨 앞 값은 사용자가 마음대로 넣을 수 있어 믿지 않는다)"""
    import logging   # TODO(임시): Render 앞단에서 실제 IP가 어느 헤더에 오는지 확인용. 확인 후 지움
    logging.getLogger(__name__).warning(
        "IPDEBUG xff=%r cf=%r tci=%r xri=%r peer=%r", request.headers.get("x-forwarded-for"),
        request.headers.get("cf-connecting-ip"), request.headers.get("true-client-ip"),
        request.headers.get("x-real-ip"), request.client.host if request.client else None)
    xff = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if parts:
        return parts[-1]
    return request.client.host if request.client else "unknown"


def _roll_day() -> None:
    today = dt.datetime.now(KST).date()   # 한국 시간 자정에 초기화
    if _day["date"] != today:
        _day.update(date=today, per_ip={}, **{"global": 0})


def take(ip: str) -> str | None:
    """질문 1회를 쓴다. 제한에 걸리면 안내 문구, 통과면 None."""
    with _lock:
        _roll_day()
        if _day["per_ip"].get(ip, 0) >= PER_IP_DAILY:
            return LIMIT_PER_IP_MSG
        if _day["global"] >= GLOBAL_DAILY:
            return LIMIT_GLOBAL_MSG
        _day["per_ip"][ip] = _day["per_ip"].get(ip, 0) + 1
        _day["global"] += 1
        return None


def refund(ip: str) -> None:
    """Gemini 호출이 실패하면 횟수를 돌려준다 (사용자 탓이 아니므로)."""
    with _lock:
        if _day["per_ip"].get(ip, 0) > 0:
            _day["per_ip"][ip] -= 1
        if _day["global"] > 0:
            _day["global"] -= 1


def cache_get(key: tuple) -> dict | None:
    with _lock:
        hit = _cache.get(key)
        if not hit:
            return None
        if time.time() - hit[0] > CACHE_SECONDS:
            del _cache[key]
            return None
        _cache.move_to_end(key)
        return hit[1]


def cache_put(key: tuple, value: dict) -> None:
    with _lock:
        _cache[key] = (time.time(), value)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)


def reset() -> None:
    """테스트용"""
    with _lock:
        _day.update(date=None, per_ip={}, **{"global": 0})
        _cache.clear()
