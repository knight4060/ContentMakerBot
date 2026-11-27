# ContentMakerBot

Telegram content assistant built with Python and Aiogram 3.

## Current foundation

- Manual language selection: Uzbek, English, Russian.
- Main menu matching the agreed product structure.
- Supabase persistence for Telegram users and language preference.
- Server-only Supabase service-role client.
- Environment-based secrets; `.env` is excluded from Git.
- Gemini, downloader, SEO generation, subscriptions, and referral workflows are planned next modules.

## Requirements

- Python 3.11+
- A Telegram bot token from BotFather
- A Supabase project
- Supabase **service-role/secret key** stored only on the trusted server
- Gemini API key for AI features

## Local setup

1. Clone this private repository.
2. Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   # Windows: .venv\\Scripts\\activate
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in:
   - `BOT_TOKEN`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `ADMIN_IDS` (comma-separated Telegram numeric IDs)
   - `GEMINI_API_KEY` when enabling AI features

4. Run:

   ```bash
   python -m bot.main
   ```

## Optional YouTube cookies (advanced)

YouTube may temporarily block datacenter IP addresses with a “Sign in to confirm you’re not a bot” challenge. As an optional workaround, the downloader can use a Base64-encoded Netscape-format cookies export:

1. Use a separate, low-value Google account if you choose to try this. Cookies are equivalent to a logged-in session; anyone who obtains them may access that account.
2. Export YouTube cookies in Netscape `cookies.txt` format using a trusted local browser extension or tool. Do not send the file to anyone.
3. Base64-encode the file locally. For example, on Linux/macOS: `base64 -w 0 cookies.txt`; on Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("cookies.txt"))`.
4. Add the resulting value to the hosting provider's secret Environment Variables as `YOUTUBE_COOKIES_BASE64`. Do not commit it to Git, put it in source code, or paste it into Telegram/chat.
5. Restart/redeploy the bot. Cookies are used only for YouTube URLs, written to a temporary file with restricted permissions, and removed after the yt-dlp call. They are not logged.

Cookies may expire, and YouTube can still reject them, especially when the bot's server IP differs from the IP that created the session. This is a best-effort workaround, not a guaranteed fix. Remove the environment variable to disable it.

## Security

- Never commit `.env`.
- Never put the Supabase service-role/secret key in a browser, public frontend, or Telegram message.
- Never share Google cookies; treat them like passwords.
- The publishable key is not a substitute for the server-side service-role key.
- The database currently denies `anon` and `authenticated` access to the bot's tables; use the trusted bot server.
- Configure only trusted Telegram numeric IDs in `ADMIN_IDS`.

## Development status

Some workflows are still under development. Verify each feature against live API and hosting logs before treating it as production-ready.
