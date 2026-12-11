/* Gemini 중계 함수 (Vercel 서버리스, 미국 iad1에서 실행)
   Render 서버(싱가포르)에서 Gemini를 바로 부르면 "User location is not supported"(400)로 거절된다.
   그래서 백엔드가 이 함수로 요청을 보내고, 이 함수가 Gemini에 대신 요청한다.
   - 비밀값 헤더(x-proxy-secret)가 맞아야만 동작한다 (아무나 쓰는 공개 중계가 되지 않게).
   - 필요한 Vercel 환경변수: GEMINI_API_KEY, GEMINI_PROXY_SECRET */
export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST만 됩니다' });

  const secret = process.env.GEMINI_PROXY_SECRET;
  if (!secret || req.headers['x-proxy-secret'] !== secret) {
    return res.status(401).json({ error: '인증 실패' });
  }

  const model = String(req.query.model || '');
  if (!/^gemini-[a-z0-9.\-]+$/.test(model)) {
    return res.status(400).json({ error: '모델 이름이 올바르지 않습니다' });
  }

  const r = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-goog-api-key': process.env.GEMINI_API_KEY },
      body: typeof req.body === 'string' ? req.body : JSON.stringify(req.body),
    },
  );
  res.status(r.status).setHeader('Content-Type', 'application/json');
  res.send(await r.text());
}
