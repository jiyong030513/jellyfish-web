/* 페이지 뒷배경 — Figma 배경 이미지(1440×1936)를 네 모서리 조각으로 나눈 것
   화면 폭이 1440보다 넓거나 좁아도 도형이 항상 화면 가장자리에 붙고,
   페이지 길이가 달라져도 아래 두 도형은 페이지 맨 아래에 붙는다.
   조각 가장자리는 투명하게 번지게 처리해서 배경색(#050506) 위에 이음매 없이 겹친다.

   그림은 AVIF(4:4:4)로 보여 주고, AVIF를 못 읽는 브라우저는 원본 WebP(무손실)를 받는다.
   그림을 바꿀 때는 .webp 와 .avif 를 같이 바꾼다.

   사용법: 페이지 맨 바깥 요소(position: relative) 안 첫 줄에 <PageBackground /> 를 넣고,
          실제 내용은 position: relative; z-index: 1 로 위에 올린다. */
import topLeft from '../assets/background/top-left.webp';
import topLeftAvif from '../assets/background/top-left.avif';
import topRight from '../assets/background/top-right.webp';
import topRightAvif from '../assets/background/top-right.avif';
import bottomLeft from '../assets/background/bottom-left.webp';
import bottomLeftAvif from '../assets/background/bottom-left.avif';
import bottomRight from '../assets/background/bottom-right.webp';
import bottomRightAvif from '../assets/background/bottom-right.avif';
import './PageBackground.css';

const PIECES = [
  { key: 'tl', src: topLeft, avif: topLeftAvif, w: 380, h: 640 },
  { key: 'tr', src: topRight, avif: topRightAvif, w: 800, h: 740 },
  { key: 'bl', src: bottomLeft, avif: bottomLeftAvif, w: 700, h: 336 },
  { key: 'br', src: bottomRight, avif: bottomRightAvif, w: 440, h: 556 },
];

export function PageBackground() {
  return (
    <div className="jc-page-bg" aria-hidden="true">
      {PIECES.map((p) => (
        <picture key={p.key}>
          <source srcSet={p.avif} type="image/avif" />
          <img
            className={`jc-page-bg__piece jc-page-bg__piece--${p.key}`}
            src={p.src}
            width={p.w}
            height={p.h}
            alt=""
            decoding="async"
            draggable="false"
          />
        </picture>
      ))}
    </div>
  );
}
