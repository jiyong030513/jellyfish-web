/* 위험 등급과 색. 색은 tokens.css의 --color-risk-* 와 같은 값 (지도 마커처럼 CSS 변수를 못 쓰는 곳에서 사용) */
const risk = {
  veryHigh: '#EF4444',
  high: '#F97316',
  medium: '#EAB308',
  low: '#22C55E',
  noData: '#94A3B8',
};

/**
 * 위험 등급 (Figma 지도 범례 기준)
 *   매우 높음 60% 이상 / 높음 40~60% / 보통 20~40% / 낮음 0~20% / 자료 없음·시즌 아님
 * @param {number|null|undefined} percent 출현율·예측 위험 지수 (0~100, %)
 */
export function riskLevel(percent) {
  if (percent === null || percent === undefined || Number.isNaN(percent)) {
    return { key: 'noData', label: '자료 없음', color: risk.noData };
  }
  if (percent >= 60) return { key: 'veryHigh', label: '매우 높음', color: risk.veryHigh };
  if (percent >= 40) return { key: 'high', label: '높음', color: risk.high };
  if (percent >= 20) return { key: 'medium', label: '보통', color: risk.medium };
  return { key: 'low', label: '낮음', color: risk.low };
}
