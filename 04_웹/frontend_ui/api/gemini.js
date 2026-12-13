/* Gemini 중계 함수 (Vercel 서버리스, vercel.json의 리전에서 실행)
   Render 서버(싱가포르)에서 Gemini를 바로 부르면 "User location is not supported"(400)로 거절된다.
   그래서 백엔드가 이 함수로 요청을 보내고, 이 함수가 Gemini에 대신 요청한다.
   - 비밀값 헤더(x-proxy-secret)가 맞아야만 동작한다 (아무나 쓰는 공개 중계가 되지 않게).
   - 비밀값이 새더라도 한 번에 쓸 수 있는 양을 묶어 둔다: 요청 크기, 출력 토큰, 도구 사용 금지.
   - 필요한 Vercel 환경변수: GEMINI_API_KEY, GEMINI_PROXY_SECRET */
import { timingSafeEqual } from 'node:crypto';

const MAX_BODY_BYTES = 64_000;   // 시스템 프롬프트 + 자료 + 질문 + 이전 대화 6개(한글 1자 = 3바이트)면 충분
const MAX_OUTPUT_TOKENS = 1024;

function sameSecret(a, b) {
  const x = Buffer.from(String(a || ''));
  const y = Buffer.from(String(b || ''));
  return x.length === y.length && timingSafeEqual(x, y);
}

export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST만 됩니다' });

  const secret = process.env.GEMINI_PROXY_SECRET;
  if (!secret || !sameSecret(req.headers['x-proxy-secret'], secret)) {
    return res.status(401).json({ error: '인증 실패' });
  }

  const model = String(req.query.model || '');
  if (model.length > 60 || !/^gemini-[a-z0-9.\-]+$/.test(model)) {
    return res.status(400).json({ error: '모델 이름이 올바르지 않습니다' });
  }

  let body;
  try {
    body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
  } catch {
    return res.status(400).json({ error: '요청 형식이 올바르지 않습니다' });
  }
  if (!body || typeof body !== 'object' || !Array.isArray(body.contents)) {
    return res.status(400).json({ error: '요청 형식이 올바르지 않습니다' });
  }
  // 우리 백엔드가 쓰는 항목만 남긴다 (도구 호출·검색 연결 등은 막음)
  const gen = { ...(body.generationConfig || {}) };
  gen.maxOutputTokens = Math.min(Number(gen.maxOutputTokens) || MAX_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS);
  delete gen.candidateCount;
  const safe = { systemInstruction: body.systemInstruction, contents: body.contents, generationConfig: gen };
  const payload = JSON.stringify(safe);
  if (Buffer.byteLength(payload) > MAX_BODY_BYTES) {
    return res.status(413).json({ error: '요청이 너무 큽니다' });
  }

  try {
    const r = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'x-goog-api-key': process.env.GEMINI_API_KEY },
        body: payload,
      },
    );
    res.status(r.status).setHeader('Content-Type', 'application/json');
    return res.send(await r.text());
  } catch {
    return res.status(502).json({ error: 'Gemini 연결 실패' });
  }
}
