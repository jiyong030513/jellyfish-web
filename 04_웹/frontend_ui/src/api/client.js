/* FastAPI 연결
   .env 에 VITE_API_BASE=http://localhost:8000/api/ui 처럼 서버 주소를 넣으면 실제 서버를 쓴다.
   주소가 비어 있으면 mock.js 의 예시 데이터로 돌아간다 (개발용).
   서버 요청이 실패하면 오류를 그대로 알린다. 가짜 위험도가 실제처럼 보이면 안 되기 때문이다.
   화면 시연용으로만 VITE_MOCK_FALLBACK=true 를 적으면 목록·상세를 예시 데이터로 대신 보여 준다.
   서버 응답(snake_case) → 화면 컴포넌트 props(camelCase) 변환은 이 파일에서만 한다. */
import { mockBeaches, mockBeachDetail, mockChat } from './mock.js';

export const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '');
const FALLBACK = import.meta.env.VITE_MOCK_FALLBACK === 'true';
export const isMock = () => !API_BASE;

async function request(path, options) {
  const res = await fetch(`${API_BASE}${path}`, {
    // 본문이 있을 때만 Content-Type을 보낸다 → GET은 브라우저의 사전 확인(OPTIONS) 요청이 안 생김
    ...(options?.body ? { headers: { 'Content-Type': 'application/json' } } : {}),
    ...options,
  });
  if (!res.ok) {
    const err = new Error(`${res.status} ${res.statusText} — ${path}`);
    err.status = res.status;
    try {
      const j = await res.json();
      if (typeof j.detail === 'string') err.detail = j.detail; // 서버가 보낸 안내 문구 (예: 횟수 제한)
    } catch { /* 본문 없음 */ }
    throw err;
  }
  return res.json();
}

/* ───── 받은 자료 기억해 두기 (GET 전용, 새로고침하면 사라짐) ─────
   주소(해수욕장·날짜·예측 기간)가 같으면 5분 동안 다시 부르지 않고, 진행 중인 요청은 함께 쓴다.
   서버가 정상으로 답한 것만 남긴다 (실패·예시 데이터는 저장 안 함).
   진행 중에 clearCache()로 비워지면 그 응답은 부른 쪽에만 전달되고 저장소로 돌아오지 않는다. */
const CACHE_MS = 5 * 60 * 1000;
const CACHE_MAX = 60;
const cache = new Map(); // 주소 → { promise, doneAt }  (doneAt이 null이면 진행 중)

export const clearCache = () => cache.clear();

function cachedGet(path) {
  const hit = cache.get(path);
  if (hit && (hit.doneAt == null || Date.now() - hit.doneAt < CACHE_MS)) return hit.promise;
  const entry = { promise: null, doneAt: null };
  entry.promise = request(path).then(
    (data) => { entry.doneAt = Date.now(); return data; },
    (err) => { if (cache.get(path) === entry) cache.delete(path); throw err; },
  );
  cache.delete(path); // 만료된 것을 지우고 맨 뒤에 새로 넣음
  cache.set(path, entry);
  if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value); // 가장 오래된 것부터 버림
  return entry.promise;
}

// 서버가 없으면 예시 데이터, 있으면 서버 (실패 시 예시 데이터는 VITE_MOCK_FALLBACK=true일 때만)
async function withFallback(call, mock) {
  if (isMock()) return mock();
  try {
    return await call();
  } catch (err) {
    if (!FALLBACK) throw err;
    console.warn('[jellycast] 서버 요청 실패, 예시 데이터로 표시합니다:', err.message);
    return mock();
  }
}

/* ───── 해수욕장 목록 (지도 마커) ─────
   GET /beaches?date=2026-11-11 */
export async function fetchBeaches({ date }) {
  const raw = await withFallback(
    () => cachedGet(`/beaches?date=${encodeURIComponent(date)}`),
    () => mockBeaches({ date }),
  );
  return {
    weekLabel: raw.week_label,
    beaches: raw.beaches.map((b) => ({
      id: b.id, name: b.name, region: b.region, lat: b.lat, lng: b.lng,
      averagePercent: b.average_percent,
      forecastPercent: b.forecast_percent ?? {}, // { "1": 12.1, "2": 4.2, "4": 11.2 }
    })),
  };
}

/* ───── 선택한 해수욕장 상세 (카드 4개 + 안내 + 그래프) ─────
   GET /beaches/{id}?date=2026-11-11 */
export async function fetchBeachDetail(id, { date }) {
  const raw = await withFallback(
    () => cachedGet(`/beaches/${id}?date=${encodeURIComponent(date)}`),
    () => mockBeachDetail(id, { date }),
  );
  const { beach: b, forecast: f, observation: o, notice: n, season: s } = raw;
  return {
    beach: {
      id: b.id, name: b.name, region: b.region, size: b.size,
      weekLabel: b.week_label, averagePercent: b.average_percent, species: b.species ?? [],
    },
    forecast: { items: f.items, reportDate: f.report_date },
    obs: {
      reportDate: o.report_date, regionName: o.region_name, regionRate: o.region_rate,
      station: o.station, stationDistance: o.station_distance,
      weekLabel: b.week_label, avgTemp: o.avg_temp,
      latestLabel: o.latest_label, latestTemp: o.latest_temp,
    },
    notice: n,
    season: { data: s.data, selectedIndex: s.selected_index, isExample: !!s.is_example },
  };
}

/* ───── 위험 지수 상위 10곳 ─────
   GET /top?date=2026-11-11&k=1 */
export async function fetchTop({ date, weeks }) {
  // 순위는 예시 데이터가 없다 → 서버 실패를 '자료 없음'으로 바꾸지 않고 오류로 알린다
  if (isMock()) return { title: `${weeks}주 뒤 위험 지수 상위 10곳`, week: '', items: [] };
  return cachedGet(`/top?date=${encodeURIComponent(date)}&k=${weeks}`);
}

/* ───── 챗봇 ─────
   POST /chat  (이지용님 jellycast-chat 서버와 같은 형식)
   history: [{ role: 'user' | 'model', text }] 최근 10개 */
export async function sendChat({ message, beachId, horizonWeeks, date, history = [] }) {
  const body = {
    message,
    date: date ?? null, // 화면에서 고른 날짜 → 챗봇 숫자 = 화면 숫자
    beach_id: beachId ?? null,
    horizon_weeks: horizonWeeks ?? null,
    history: history.slice(-10).map(({ role, text }) => ({ role, text })),
  };
  if (isMock()) return mockChat(body);
  // 실패(연결 끊김·429 횟수 제한 등)는 예시 답변으로 덮지 않는다 → 대화창이 119 안내가 든 오류 문구를 보여 준다
  return request('/chat', { method: 'POST', body: JSON.stringify(body) });
}
