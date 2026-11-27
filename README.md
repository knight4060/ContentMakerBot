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
- Gemini API key for AI features (not yet wired into handlers)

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

## Security

- Never commit `.env`.
- Never put the Supabase service-role/secret key in a browser, public frontend, or Telegram message.
- The publishable key is not a substitute for the server-side service-role key.
- The database currently denies `anon` and `authenticated` access to the bot's tables; use the trusted bot server.
- Configure only trusted Telegram numeric IDs in `ADMIN_IDS`.

## Development status

This commit is the initial bot foundation. Menu actions currently return clear “coming next” messages; video downloading, Gemini analysis, generation, billing, referral qualification, admin panel, and production deployment are not implemented yet.
