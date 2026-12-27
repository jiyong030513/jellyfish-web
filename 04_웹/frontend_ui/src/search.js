/* 해수욕장 찾기: 자동완성과 검색 버튼이 같은 순서를 쓴다
   이름이 정확히 같은 곳 → 이름 앞글자 → 이름 안 → 지역 순 ("월포"가 "두곡월포"보다 먼저) */
const norm = (s) => String(s ?? '').replace(/\s+/g, '').toLowerCase();
const short = (s) => norm(s).replace(/해수욕장$/, '');

export function findBeaches(items, query) {
  const key = short(query) || norm(query);
  if (!key) return [];
  const ranks = [[], [], [], []];
  for (const b of items) {
    const name = norm(b.name);
    if (short(b.name) === key) ranks[0].push(b);
    else if (name.startsWith(key)) ranks[1].push(b);
    else if (name.includes(key)) ranks[2].push(b);
    else if (norm(b.region).includes(key)) ranks[3].push(b);
  }
  return ranks.flat();
}

export const isSameName = (b, query) => short(b?.name) === short(query);
