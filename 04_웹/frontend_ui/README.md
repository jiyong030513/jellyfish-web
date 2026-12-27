# 젤리캐스트 웹 화면 (React + Vite)

Figma 최종 시안(메인 화면 · 수정 카드 로딩 상태) 그대로의 화면에
실제 지도(Leaflet), FastAPI 연결, 검색·날짜·업데이트 동작, 챗봇 대화창까지 붙인 버전입니다.

## 바로 실행

```bash
npm install
npm run dev            # http://localhost:5173
```

서버 주소(`VITE_API_BASE`)를 적지 않으면 예시 데이터로 돌아갑니다 (위험 상위 10곳은 예시 자료가 없어 빈 목록). FastAPI에 붙일 때는:

```bash
cp .env.example .env   # VITE_API_BASE=http://localhost:8000/api/ui 확인
npm run dev
```

배포용은 `npm run build` → `dist/` 폴더를 올리면 됩니다. 보통은 `04_웹`에서 `python run.py`로 백엔드와 같이 실행합니다.

## 서버 연결

화면은 `VITE_API_BASE`(배포에서는 Render 백엔드의 `/api/ui`) 아래 4개 주소를 부릅니다. 백엔드 구현은 `04_웹/backend/ui_api.py`, 응답 형식은 `API.md`에 있습니다.

| 주소 | 쓰는 곳 |
|---|---|
| `GET /beaches?date=` | 지도 마커 · 검색 |
| `GET /beaches/{id}?date=` | 카드 · 안내 · 그래프 |
| `GET /top?date=&k=` | 위험 지수 상위 10곳 |
| `POST /chat` | AI 상담봇 |

서버 요청이 실패하면 숫자 대신 "정보를 불러오지 못했어요" 안내를 보여 주고, 업데이트 버튼으로 다시 시도합니다. 상담봇은 119 안내가 든 오류 문구를 보여 줍니다.
예시 데이터(`src/api/mock.js`)는 `VITE_API_BASE`가 비어 있을 때만 나옵니다. 화면 시연용으로 `VITE_MOCK_FALLBACK=true`를 적으면 목록·상세 실패 때도 예시 데이터를 쓰지만, 가짜 위험도가 실제처럼 보이므로 배포에서는 `false`로 둡니다.

## 동작

| 하는 것 | 결과 |
|---|---|
| 처음 열기 · 날짜 변경 · 업데이트 버튼 | 목록과 상세를 다시 불러옴, 그동안 시안의 로딩 화면 |
| 5분 안에 본 해수욕장·날짜를 다시 볼 때 | 기억해 둔 값을 바로 씀 (서버 요청 없음). 업데이트 버튼은 기억을 모두 비우고 새로 받음 |
| 지도 마커 클릭 · 검색 | 그 해수욕장으로 지도 이동, 카드·그래프만 다시 불러옴 |
| 검색어 | 해수욕장 이름 → 지역 순으로 찾아 첫 번째 선택. 없으면 왼쪽 카드 안내 문구로 알림 |
| 지도색 기준 · 예측 기간 | 이미 받은 값으로 마커 색만 바뀜 (서버 요청 없음) |
| 전국 보기 · + / − | 지도 전국 범위 · 확대 · 축소 |
| 오른쪽 아래 "해파리 AI 가이드" | 대화창 열림. 선택한 해수욕장과 예측 기간을 같이 보냄. 응급이면 119 버튼, 답변마다 출처. Esc로 닫기 |

## 폴더

```
src/
  App.jsx               메인 화면 배치
  hooks/useJellyCast.js 화면 상태 + 불러오기 흐름 (날짜·선택·검색·업데이트)
  api/
    client.js           FastAPI 요청 + 응답 → 화면 데이터 변환 (서버 바뀌면 여기만 수정)
    mock.js             서버 없을 때 예시 응답 (17개 해수욕장)
    week.js             날짜 ↔ 'N월 M주' 변환
  components/
    BeachMap.jsx        Leaflet 지도 (마커 색칠·선택·이동)
    ChatPanel.jsx       챗봇 대화창
    InfoModal.jsx       위쪽 메뉴 안내 팝업
    PageBackground.jsx  배경 그림
    basics.jsx, sections.jsx, icons.jsx, components.css   시안 컴포넌트
  styles/tokens.css, tokens.js   Figma 글꼴·색·간격
  page.css              1344px 화면 배치
  responsive.css        반응형 (3단 → 2단 → 1단)
  dev/Sheet.jsx         개발용 컴포넌트 모음 (주소 뒤 #sheet)
API.md                  서버 응답 형식
.env.example            서버 주소·지도 타일 설정
```

## 참고

- 개발 중(`npm run dev`)에는 왼쪽 아래에 화면 / 컴포넌트 시트 / 로딩 화면 고정 버튼이 보입니다. 배포한 화면에서는 주소 뒤에 `#dev`를 붙일 때만 나옵니다.
- 지도 타일은 OpenStreetMap 무료 타일입니다. 시연에는 충분하지만 실제 서비스로 많이 쓰려면 VWorld 등 다른 타일로 바꾸는 게 좋아요 (`.env`의 `VITE_MAP_TILE_URL`).
- 예시 데이터의 숫자와 해수욕장 좌표는 화면 확인용이며 실제 관측·예측값이 아닙니다.
