# 04_웹 — 해파리 위험도 조회 (React + FastAPI)

이 프로젝트의 **최종 웹**입니다.
DB 조회·위험도 계산은 `02_데이터수집\서비스로직.py`를 그대로 불러 쓰고, 이 폴더는 화면(React)과 API(FastAPI)만 담당합니다.
DB 접속 정보는 `02_데이터수집\db.py`가 `.env`에서 읽습니다 (이 폴더에는 비밀번호가 없음).

## 실행

```
cd 04_웹
python run.py
```

- 백엔드(FastAPI, 8000번)와 프론트엔드(Vite, 5173번)가 같이 켜지고 브라우저가 자동으로 열립니다 → http://localhost:5173
- 끌 때는 **Ctrl + C 한 번** → 둘 다 꺼집니다.
- 처음 실행할 때는 `npm install`을 자동으로 합니다 (1~2분). Node.js(LTS)가 있어야 하고, DB는 `.env`가 가리키는 곳(현재 클라우드 TiDB)을 씁니다.
- API 문서(자동 생성): http://127.0.0.1:8000/docs
- 필요한 파이썬 패키지: `pip install -r backend\requirements.txt` (FastAPI, uvicorn, pandas, numpy, pymysql, google-genai). 테스트까지 하려면 `requirements-dev.txt` (pytest, httpx, 비교용 scikit-learn 추가)

## 배포 (인터넷 공개)

**공유 링크: https://jellyfish-web-one.vercel.app**

| 역할 | 서비스 (모두 무료) | 주소 |
|---|---|---|
| 화면 (React) | Vercel | https://jellyfish-web-one.vercel.app |
| 백엔드 (FastAPI) | Render (싱가포르) | https://jellyfish-api-e3lz.onrender.com (`/docs`에서 API 확인) |
| DB | TiDB Cloud Starter (도쿄, MySQL 호환) | `02_데이터수집\.env`의 MYSQL_ 값 |

- DB 이전: `02_데이터수집\클라우드_이전.py`가 내 PC MySQL의 테이블·데이터를 그대로 옮기고, 뷰 7개는 원본 SQL2_views.sql로 다시 만든다.
  TiDB에는 공간 함수가 없어 v_해수욕장가중치의 `ST_Distance_Sphere`만 같은 하버사인 공식(반지름 6,370,986m)으로 바꿔 실행 (원본 파일은 그대로).
  이전 후 테이블 11개·뷰 7개의 모든 값이 내 PC와 같음을 확인.
- 비밀번호·키는 `02_데이터수집\.env`(GitHub에 올라가지 않음)와 Render 환경변수에만 있음.
- 매주 갱신: `update_all.py`가 클라우드 DB에 직접 쓰고, 마지막에 Render의 `/api/reload`를 호출해 웹이 새 자료를 읽음.
  공개된 주소라 한 번에 하나만, 마지막 시도(실패 포함)부터 10분에 한 번만 실제로 읽는다. 응답의 `갱신됨`이 false면 `재시도초` 뒤에 다시 요청
  (`update_all.py`가 자동으로 함). 읽기에 실패하면 503을 돌려주고 기존 자료로 계속 서비스. 성공하면 상담봇이 저장해 둔 답도 비움.
- Render 무료 서버는 15분간 접속이 없으면 잠든다 (깨우는 데 1분 정도).
  → UptimeRobot(무료)이 5분마다 `https://jellyfish-api-e3lz.onrender.com/api/health`에 접속해 잠들지 않게 함.
  Render 무료는 월 750시간이라 서버 1대를 24시간 켜 둬도 한도 안 (다른 무료 서버를 추가하면 시간을 나눠 씀).
- 코드 수정 반영
  - GitHub `main`에 push하면 화면(Vercel)과 백엔드(Render)가 둘 다 자동 배포 (아래 "배포·자동 갱신" 참고)

## 폴더 구조

```
04_웹
├─ run.py                 백엔드 + 화면 같이 실행
├─ backend
│  ├─ main.py             FastAPI. 02_데이터수집의 서비스로직.py · db.py를 import
│  ├─ ui_api.py           화면용 API (/api/ui/beaches, /api/ui/beaches/{id}, /api/ui/top)
│  └─ jellycast/          AI 상담봇 (chat.py · rag.py · forecast.py · knowledge/)
└─ frontend_ui            최종 화면 (Figma 시안 기반, Vite + React JSX + Leaflet)
   └─ src
      ├─ App.jsx          전체 배치
      ├─ api/             서버 호출(client.js), 주차 계산(week.js)
      ├─ hooks/           useJellyCast.js (날짜·선택·검색 상태)
      └─ components/      지도 · 카드 · 상위 10곳 · 안내 팝업 · 상담봇 · 그래프(SVG)
```

## 화면 → API → SQL 대응

백엔드는 시작할 때 서비스로직.py의 SQL을 **한 번** 실행해 메모리에 두고, 이후 요청은 메모리에서 계산합니다.

| 화면 | API | 쓰는 SQL (서비스로직.py) |
|---|---|---|
| 지도 마커 · 검색 자동완성 | `GET /api/ui/beaches?date=` | 해수욕장, 평년(`v_해수욕장주간위험도`), 예측(`권역예측` × 가중치) · 보고(`출현기록` · `주간보고`) · 가중치(`v_해수욕장가중치`) |
| 요약 · 예측 · 관측 카드, 예측 정보 안내, 5~12월 그래프 | `GET /api/ui/beaches/{id}?date=` | 평년, 예측 · 보고 · 가중치, 관측(`관측자료`) |
| 위험 지수 상위 10곳 | `GET /api/ui/top?date=&k=` | 예측 · 보고 · 가중치 |
| AI 가이드(상담봇) | `POST /api/ui/chat` | 위와 같은 예보 자료 + 대비수칙 문서 검색 |
| DB 다시 불러오기 | `POST /api/reload` | 모두 다시 실행 |

(예전 화면용 `/api/*` 주소도 백엔드에 남아 있음)

1·2·4주 뒤 값: 선택한 날짜 14일 안에 주간보고가 있으면 그 보고를 넣은 **모델 예측**("○○ 주간보고를 넣은 모델 예측" 배지),
없으면 같은 시기 주간보고 비율 × 해수욕장 가중치인 **평년 기준 전망**("평년 기준 전망" 배지)입니다.

## 숫자 확인

| 경우 | 1주 뒤 | 2주 뒤 | 4주 뒤 | 방식 |
|---|---|---|---|---|
| 2023-08-10 해운대 | 41.0% | 39.5% | 40.2% | 2023년 8월 4일 주간보고 모델 예측 |
| 2026-11-08 상주은모래비치 | 14.6% | 5.4% | 11.9% | 2026년 10월 30일 주간보고 모델 예측 |
| 2027-07-17 무창포 | 68.5% | 68.5% | 100% (상한) | 평년 기준 전망 |

로컬 실행, 클라우드 DB, 배포 사이트에서 모두 같은 값임을 확인.

## 화면 기능
- 조건: 날짜(기본 오늘), 해수욕장 검색(이름 일부 자동완성, ↑↓·Enter), 지도 색 기준(평년 출현율 / 예측 위험 지수), 예측 기간(1·2·4주)
- 지도: 해수욕장 270곳을 등급 색 원으로 표시, 마우스를 올리면 이름·값, 클릭·검색하면 flyTo로 이동 + 강조 원, "전국 보기" 버튼
- 상세: 평년 출현율(어종별), 1·2·4주 뒤 위험 지수(모델 예측 / 평년 기준 전망 배지, ⓘ 계산 근거), 최근 주간보고, 가중치, 연결 관측소
- 그래프: 5~12월 평년 출현율 (통합·노무라·보름달·기타, 선택한 주 세로선)
- 위쪽 메뉴: 데이터 출처 · 모델 안내 · 관측소 정보 · 이용 안내 (팝업)
- 위험 지수 상위 10곳 (누르면 그 해수욕장으로 이동)
- 반응형: 3단(넓은 화면) → 2단 → 1단(휴대폰)

## AI 해파리 상담봇 (`backend/jellycast/`, `POST /api/chat`)
- RAG: 예보(서비스로직 자료, 화면과 같은 숫자) + 대비수칙 자료(`backend/jellycast/knowledge/*.md`) 검색 → Gemini 답변 + 서버가 출처 첨부
- 요청: `{ message, beach_id?: "B149", horizon_weeks?: 1|2|4, date?: "2023-08-10", history?: [{role, text}] }` (date = 화면에서 고른 날짜 → 화면과 같은 숫자)
- 답: 예보 + 시즌(평년 출현율 최고 주) + 위험 낮은 곳 추천(질문에 적은 지역·기간 → 화면에서 고른 해수욕장의 지역·기간 → 전국 순), 답 아래 📍해수욕장 버튼 → 지도 이동 → 응답: `{ answer, emergency, forecast, sources }`
- `emergency: true`면 답변 위에 "응급 상황이면 바로 119" 버튼 (ChatPanel.jsx)
- Gemini 호출 경로: Render 백엔드 → Vercel 중계 함수(`frontend_ui/api/gemini.js`, 비밀값 헤더 필요) → Gemini.
  Gemini 키(`GEMINI_API_KEY`)는 **Vercel 환경변수에만**. Render에는 `GEMINI_PROXY_URL`, `GEMINI_PROXY_SECRET`, `GEMINI_MODEL`만
- 악용 방지(`backend/jellycast/guard.py`): 한 사람(IP)당 하루 10번, 서버 전체 하루 300번(넘으면 상담봇만 쉼, 지도·예보는 정상),
  같은 질문 1시간 캐시, 질문 500자·이전 대화 6개, 출력 1000토큰, 응급 질문은 제한 중에도 119 안내.
  Gemini 호출이 확실히 실패하면(접속 거부·HTTP 오류) 횟수를 돌려주지만, 시간 초과(30초)·빈 응답은 이미 호출됐을 수 있어 1번으로 센다.
  숫자는 Render 환경변수 `CHAT_PER_IP_DAILY`, `CHAT_GLOBAL_DAILY`, `CHAT_CACHE_SECONDS`로 조정. IP는 `CF-Connecting-IP`(Render 앞단 Cloudflare)로 판별
- `knowledge/` 6개 파일(답변원칙·응급처치·대처요령·예방수칙·출현정보·독성해파리) 포함. 없으면 `/api/chat`만 503
- 대비수칙 검색은 글자 n-gram TF-IDF를 numpy로 직접 계산 (`rag.py`). 서버는 scikit-learn을 쓰지 않고, 테스트에서 결과가 같은지만 비교
- 테스트: `cd backend && pip install -r requirements-dev.txt && pytest -q` (DB·키 없이 돌아감)

## 배포·자동 갱신
- 화면(Vercel): GitHub `main`에 올리면 자동 배포 (Root Directory `04_웹/frontend_ui`)
- 백엔드(Render): GitHub `main`에 올리면 자동 배포 (Render GitHub 앱이 이 저장소에만 설치됨)
- 주간 자동 갱신: GitHub Actions `.github/workflows/weekly-update.yml`, 매주 금요일 10시 23분(한국 시간). 비밀값은 저장소 Secret `UPDATE_ENV`.
  실행 기록은 저장소 Actions 탭. 기상청 API허브가 느리거나 일부 지점이 504면 그 지점만 건너뛰고(다음 주에 다시 받음)
  예측·웹 갱신은 진행. 이때 실행 결과는 "실패"(종료 코드 1)로 표시되고 GitHub가 메일을 보냄
