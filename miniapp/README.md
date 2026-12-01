# ContentMaker Telegram Mini App

Vite + React frontend intended to be deployed on Vercel with the project root set to `miniapp`.

## Local preview

```bash
cd miniapp
npm install
npm run dev
```

## Vercel

- Import the existing GitHub repository.
- Set **Root Directory** to `miniapp`.
- Framework preset: Vite.
- Build command: `npm run build`.
- Output directory: `dist`.
- Add `VITE_API_BASE_URL` with the HTTPS base URL of the ContentMaker backend on FadeHost.

## Telegram authentication contract

The frontend sends the raw Telegram WebApp `initData` in the `Authorization: tma <initData>` header. The backend must validate its HMAC signature and `auth_date` before trusting the user. Never trust `initDataUnsafe` as authentication and never expose the Supabase service-role key in this frontend.

Expected API endpoints (backend integration is a separate implementation step):

- `POST /api/telegram/auth` → `{ user: { id, first_name, username? }, plan, expires_at? }`
- `POST /api/video/analyze` → multipart field `video`, response `{ result }`
- `POST /api/seo/generate` → JSON `{ topic, platform, language }`, response `{ result }`
- `POST /api/advisor/chat` → JSON `{ message }`, response `{ reply }`

The frontend does not authenticate users by reading `initDataUnsafe`; it requires a successful backend response. API errors are shown in the UI.

## Design

Winter editorial direction: deep pine palette, muted silver and champagne accents, subtle snow motion, restrained glass surfaces, and custom inline SVG / Lucide SVG icons. No emoji glyphs are used in the Mini App UI.


## Backend API

The FastAPI application is hosted in the same FadeHost process as the Telegram polling bot. The bot starts Uvicorn on the hosting platform's `PORT` (local fallback: `8000`).

Available routes:

- `GET /health` — process/API health check.
- `POST /api/telegram/auth` — validates raw Telegram `initData`, checks blocked status, upserts the Telegram user, and returns their current plan.
- `POST /api/video/analyze` — accepts an MP4/MOV/WEBM multipart upload up to 20 MB, checks AI quota, analyzes with Gemini, and stores the result.
- `POST /api/seo/generate` — creates platform-specific SEO content and stores the result.
- `POST /api/advisor/chat` — Creator/Ultimate-only AI advisor with a 15-minute in-memory session.

### FadeHost environment

Keep the existing bot variables and add:

- `MINIAPP_ALLOWED_ORIGINS` — the exact Vercel HTTPS origin, e.g. `https://your-miniapp.vercel.app`.
- `API_HOST=0.0.0.0` (optional; this is the default).
- The hosting platform's `PORT` is detected automatically.

Never put `BOT_TOKEN`, Gemini credentials, or the Supabase service-role/secret key in Vercel variables or frontend code. The API validates Telegram's HMAC signature and rejects stale initData before trusting the user.

Advisor chat history is currently held in process memory and resets when the hosting process restarts. The existing Telegram bot remains a polling worker in the same process.
