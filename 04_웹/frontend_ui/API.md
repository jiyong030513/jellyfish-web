# 화면 ↔ 백엔드 API 형식

화면이 부르는 주소와 응답 JSON 형식입니다. 백엔드 구현은 `04_웹/backend/ui_api.py`이며, 실제 주소는 모두 앞에 `/api/ui`가 붙습니다 (예: `/api/ui/beaches`).

- 퍼센트 값은 모두 **0~100** (예: 12.1 = 12.1%). 서버가 DB의 0~1 값을 ×100 해서 보냅니다.
- 퍼센트 값이 없으면 `null` → 화면에 회색 "자료 없음"으로 나옵니다. 날짜·수온처럼 글자로 보내는 칸은 `"-"`입니다.
- 위험등급 색은 화면이 퍼센트로 정합니다: 매우 높음 ≥60, 높음 ≥40, 보통 ≥20, 낮음 <20 (`서비스로직.py`의 `등급_구하기`와 같은 기준).
- 'N월 M주'는 그 달 날짜를 7일씩 끊은 순번입니다 (1~7일 1주, 8~14일 2주, 15~21일 3주, 22일 이후 4주). 같은 규칙이 `src/api/week.js`에 있어요.
- 요청이 실패하면 화면은 오류 안내를 보여 줍니다. 예시 데이터(`src/api/mock.js`)는 서버 주소를 비워 둔 개발 모드에서 씁니다.

---

## 1. 해수욕장 목록 — 지도 마커

`GET /beaches?date=2026-11-11`

```json
{
  "date": "2026-11-11",
  "week_label": "11월 2주",
  "beaches": [
    {
      "id": "B001",
      "name": "화진해수욕장",
      "region": "경상북도 포항시 · 경북권역",
      "lat": 36.258,
      "lng": 129.378,
      "average_percent": 10.4,
      "forecast_percent": { "1": 12.1, "2": 4.2, "4": 11.2 }
    }
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `average_percent` | 조회 날짜 주의 평년 출현율 (지도색 기준 "평년 출현율"일 때 마커 색) |
| `forecast_percent` | 1·2·4주 뒤 예측 위험 지수 (지도색 기준 "예측 위험 지수" + 예측 기간 탭일 때 마커 색) |
| `id` | `/beaches/{id}`와 챗봇 `beach_id`에 그대로 쓰여요. DB의 해수욕장ID(문자열)입니다. |

## 2. 선택한 해수욕장 상세 — 카드·안내·그래프

`GET /beaches/B001?date=2026-11-11`

```json
{
  "beach": {
    "id": "B001",
    "name": "화진해수욕장",
    "region": "경상북도 포항시 · 경북권역",
    "size": "길이 750m · 너비 75m",
    "week_label": "11월 2주",
    "average_percent": 10.4,
    "species": [
      { "name": "노무라입깃(유해)", "value": 2.4 },
      { "name": "보름달물", "value": 3.6 },
      { "name": "기타", "value": 4.7 }
    ]
  },
  "forecast": {
    "items": [
      { "weeks": 1, "week": "11월 3주", "percent": 12.1 },
      { "weeks": 2, "week": "11월 4주", "percent": 4.2 },
      { "weeks": 4, "week": "12월 2주", "percent": 11.2 }
    ],
    "report_date": "2026.10.30"
  },
  "observation": {
    "report_date": "2026.10.30",
    "region_name": "경북",
    "region_rate": 4.2,
    "station": "포항 부이",
    "station_distance": "38.3km",
    "avg_temp": "19.6°C",
    "latest_label": "가장 최근 관측 (2026-11-09 주)",
    "latest_temp": "수온 20.4°C"
  },
  "notice": {
    "message": "2026-10-30 주간보고를 넣은 모델 예측입니다.",
    "model": "로지스틱 회귀 모델로 1·2·4주 뒤 대량출현이 새로 시작될 가능성을 예측했습니다."
  },
  "season": {
    "data": [
      { "label": "5월 1주", "total": 2.0, "nomura": 0.5, "moon": 2.1, "other": 1.0 }
    ],
    "selected_index": 25,
    "is_example": false
  }
}
```

| 필드 | 뜻 |
|---|---|
| `forecast.report_date` | 모델 예측에 쓴 주간보고 날짜. 최근 2주 안 예측이 없으면 `"평년 기준 전망"` |
| `season.data` | 5월 1주 ~ 12월 4주, **32개**. total=통합, nomura=노무라, moon=보름달, other=기타 |
| `season.selected_index` | 조회 날짜 주의 위치 (5월 1주=0 … 11월 2주=25). 5월 전이면 `null` |
| `season.is_example` | 서버는 항상 `false`. 예시 데이터(`mock.js`)만 `true` → 그래프 제목 옆에 "예시 데이터" 배지 |

## 3. 위험 지수 상위 10곳

`GET /top?date=2026-08-12&k=1` (k = 1, 2, 4주 뒤)

```json
{ "title": "1주 뒤 위험 지수 상위 10곳", "week": "8월 3주 (8/15~8/21)",
  "items": [{ "id": "B001", "name": "화진해수욕장", "region": "포항시 · 경북권역",
              "percent": 62.1, "label": "62.1%", "method": "모델 예측" }] }
```

`method`는 `"모델 예측"` 또는 `"평년 기준 전망"`입니다.

## 4. 챗봇

`POST /chat` — AI 상담봇 (`04_웹/backend/jellycast/`).

```json
// 요청
{ "message": "해파리에 쏘이면 어떻게 해?", "beach_id": "B149", "horizon_weeks": 1, "date": "2026-08-12",
  "history": [{ "role": "user", "text": "..." }, { "role": "model", "text": "..." }] }

// 응답
{ "answer": "...", "emergency": false, "forecast": [],
  "sources": [{ "기관": "보건복지부·중앙응급의료센터", "url": "https://www.e-gen.or.kr" }] }
```

`forecast`는 답변에 쓴 예보 목록입니다 (`beach_id`, `beach_name`, `horizon_weeks`, `risk_index` 등). 화면은 이것으로 📍 버튼을 만듭니다.
`emergency`가 `true`면 대화창 답변 위에 빨간 "119" 버튼이 붙어요.
