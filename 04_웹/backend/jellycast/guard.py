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
_cache_세대 = 0   # DB를 다시 불러올 때마다 1씩 늘어남


def client_ip(request) -> str:
    """사용자의 실제 IP.
    Render 앞에는 Cloudflare가 있고, 실제 로그로 확인한 헤더는 이렇다 (2026-12-13):
      CF-Connecting-IP = 실제 사용자 IP (Cloudflare가 덮어씀 → 사용자가 위조해 넣어도 바뀌지 않음)
      X-Forwarded-For  = "[사용자가 넣은 값...,] 사용자 IP, Cloudflare IP, Render 내부 IP"
    → CF-Connecting-IP를 쓰고, 없으면 X-Forwarded-For의 끝에서 세 번째 값을 쓴다."""
    cf = request.headers.get("cf-connecting-ip", "").strip()
    if cf:
        return cf
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if len(parts) >= 3:
        return parts[-3]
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
    """Gemini 호출이 확실히 실패하면(접속 거부, HTTP 오류 등) 횟수를 돌려준다 (사용자 탓이 아니므로).
    시간 초과·빈 응답은 Gemini가 이미 불렸을 수 있어 돌려주지 않는다 (chat.py의 호출됐을_수_있음)."""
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


def cache_generation() -> int:
    with _lock:
        return _cache_세대


def cache_clear() -> None:
    """DB를 다시 불러오면 저장해 둔 답만 비운다 (IP별·전체 횟수는 그대로)."""
    global _cache_세대
    with _lock:
        _cache_세대 += 1
        _cache.clear()


def cache_put(key: tuple, value: dict, 세대: int | None = None) -> None:
    """세대: 답을 만들기 전에 받아 둔 cache_generation(). 그 사이 DB를 다시 불러왔으면 옛 숫자이므로 저장하지 않는다."""
    with _lock:
        if 세대 is not None and 세대 != _cache_세대:
            return
        _cache[key] = (time.time(), value)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)


def reset() -> None:
    """테스트용"""
    with _lock:
        _day.update(date=None, per_ip={}, **{"global": 0})
        _cache.clear()
