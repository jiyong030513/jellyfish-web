/* 화면 상태와 데이터 흐름을 한 곳에서 관리
   - 날짜 변경 / 업데이트 버튼 → 목록 + 상세 다시 불러옴 (그동안 로딩 화면)
   - 해수욕장 선택(지도 클릭·검색) → 상세만 다시 불러옴
   - 5분 안에 본 조건은 client.js가 기억한 값을 쓰고, 업데이트 버튼은 그 기억을 모두 비우고 새로 받음
   - 지도색 기준 · 예측 기간 → 이미 받은 값으로 지도 색만 바뀜 (서버 요청 없음) */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { clearCache, fetchBeaches, fetchBeachDetail, fetchTop } from '../api/client.js';
import { today } from '../api/week.js';
import { findBeaches, isSameName } from '../search.js';

export function useJellyCast({ initialDate = today(), initialBeachId = null } = {}) {
  const [date, setDate] = useState(initialDate);
  const [basis, setBasis] = useState('average'); // 'average' 평년 출현율 | 'forecast' 예측 위험 지수
  const [weeks, setWeeks] = useState(1);          // 1 | 2 | 4
  const [selectedId, setSelectedId] = useState(initialBeachId);
  const [query, setQuery] = useState('');
  const [guide, setGuide] = useState('지도에서 해수욕장을 선택해 정보를 확인하세요.');

  const [list, setList] = useState(null);       // { weekLabel, beaches }
  const [detailResult, setDetailResult] = useState(null); // { key, data } 또는 { key, error }
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  // 목록: 날짜가 바뀌거나 업데이트를 누르면
  useEffect(() => {
    let alive = true;
    setListLoading(true);
    fetchBeaches({ date })
      .then((res) => {
        if (!alive) return;
        setList(res);
        setListError(null);
        // 선택한 곳이 목록에 없으면(처음 값이 사라진 경우 등) 목록의 첫 번째로 바꾼다
        setSelectedId((cur) => (res.beaches.some((b) => b.id === cur) ? cur : res.beaches[0]?.id ?? cur));
        setListLoading(false);
      })
      .catch((e) => {
        if (!alive) return;
        setList(null); // 이전 날짜의 지도 색이 남지 않게
        setListError(e.message);
        setListLoading(false);
      });
    return () => { alive = false; };
  }, [date, reloadKey]);

  // 상세: 선택한 해수욕장 · 날짜가 바뀌거나 업데이트를 누르면
  // 결과에 '어떤 조건으로 불렀는지'(key)를 같이 적어, 지금 조건과 다른 결과·오류는 화면에 쓰지 않는다
  const detailKey = `${selectedId}|${date}|${reloadKey}`;
  useEffect(() => {
    if (selectedId == null) return undefined;
    let alive = true;
    fetchBeachDetail(selectedId, { date })
      .then((data) => alive && setDetailResult({ key: detailKey, data }))
      .catch((e) => alive && setDetailResult({ key: detailKey, error: e.message }));
    return () => { alive = false; };
  }, [selectedId, date, detailKey]);
  const current = detailResult?.key === detailKey ? detailResult : null;
  const detail = current?.data ?? null;
  const detailLoading = selectedId != null && !current;
  const error = listError ?? current?.error ?? null;

  // 위험 상위 10곳: 날짜 · 예측 기간 · 업데이트
  const [top, setTop] = useState(null);
  useEffect(() => {
    let alive = true;
    setTop(null);
    fetchTop({ date, weeks }).then((r) => alive && setTop(r)).catch(() => alive && setTop({ items: [], failed: true }));
    return () => { alive = false; };
  }, [date, weeks, reloadKey]);

  const refresh = useCallback(() => {
    clearCache();
    setReloadKey((k) => k + 1);
  }, []);

  const select = useCallback((id) => {
    setSelectedId(id);
    setGuide('지도에서 해수욕장을 선택해 정보를 확인하세요.');
  }, []);

  // 검색: 가장 잘 맞는 곳을 선택. 이미 고른 곳과 이름이 같으면 그대로 둔다 (송정은 부산에도 강릉에도 있음)
  const search = useCallback((q) => {
    if (!q?.trim() || !list) return null;
    const cur = list.beaches.find((b) => b.id === selectedId);
    const hit = isSameName(cur, q) ? cur : findBeaches(list.beaches, q)[0];
    if (hit) {
      setSelectedId(hit.id);
      setGuide('지도에서 해수욕장을 선택해 정보를 확인하세요.');
    } else {
      setGuide(`'${q}' 검색 결과가 없어요. 해수욕장명이나 지역명을 다시 확인해 주세요.`);
    }
    return hit ?? null;
  }, [list, selectedId]);

  // 지도 마커 색에 쓸 값: 기준에 따라 평년 출현율 또는 n주 뒤 예측
  const percentOf = useCallback(
    (b) => (basis === 'average' ? b.averagePercent : b.forecastPercent?.[weeks] ?? b.forecastPercent?.[String(weeks)]),
    [basis, weeks],
  );

  const beaches = useMemo(() => list?.beaches ?? [], [list]);
  const selected = beaches.find((b) => b.id === selectedId) ?? null;

  return {
    // 조회 조건
    date, setDate, basis, setBasis, weeks, setWeeks, query, setQuery,
    // 데이터
    beaches, selected, selectedId, detail, top, weekLabel: list?.weekLabel, percentOf,
    // 상태
    listLoading, detailLoading, loading: listLoading || detailLoading, error, guide,
    // 동작
    select, search, refresh,
  };
}
