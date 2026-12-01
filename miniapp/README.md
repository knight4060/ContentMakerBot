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
