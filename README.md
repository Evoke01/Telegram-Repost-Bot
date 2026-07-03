# Axora Automations

Telegram-first SaaS for automated channel content.

Customers configure a target Telegram channel, choose a category, pay with LTC, and the platform posts AI-rewritten category news into their channel. Supabase stores users, subscriptions, invoices, referrals, configs, and dedupe logs. JustRunMy runs the Python Telegram bot and background workers.

## Current Architecture

- `saas_app.py` starts the management bot and background loops.
- `management_bot.py` handles the interactive inline-button dashboard (channels, categories, wallet, plans, settings, help, and referrals).
- `saas_worker.py` checks LTC invoices and posts category content for active subscribers.
- `supabase/schema.sql` creates the Supabase tables.
- `content_sources.py` fetches RSS/category content and keeps original article images when feeds provide them.
- `bot_poster.py` posts through the platform Telegram bot, so customers must add the bot as admin to their target channel.

The old single-user Telethon worker is still available in `main.py`, but the Docker deployment now starts `saas_app.py`.

## Category Coverage

The SaaS worker separates source pools and pre-filters items before AI rewriting. The kept categories are Crypto, Finance, Tech, AI, Hacking, Gaming, Usernames, and OGU. The Crypto category covers broader market news plus long-tail niches such as SOL, TON, Pump.fun, memecoins, DeFi, and exchanges.

## Supabase Setup

1. Create a Supabase project.
2. Open SQL Editor.
3. Run `supabase/schema.sql`.
4. Copy your project URL and service role key.

The backend uses the service role key from a private server environment only. Do not expose it in a browser or public client.

## JustRunMy Environment Variables

Required:

```env
PLATFORM_BOT_TOKEN=
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
GROQ_API_KEY=
LTC_WALLET_ADDRESS=
```

Recommended defaults:

```env
GROQ_MODEL=llama-3.1-8b-instant
DEFAULT_BRANDING_TEXT=
DEFAULT_POSTS_PER_DAY=3
INVOICE_EXPIRY_MINUTES=60
LTC_CONFIRMATIONS_REQUIRED=2
PAYMENT_POLL_SECONDS=300
POST_WORKER_SECONDS=300
LOG_LEVEL=INFO
```

## Telegram Customer Flow

1. User starts the platform bot with `/start`.
2. User configures settings and links their target channel directly through the interactive button menu.
3. User picks a category and plan.
4. User pays the exact LTC amount to the invoice wallet.
5. Payment worker confirms the transaction and activates the subscription.
6. Post worker fetches category content, rewrites it with Groq, and posts to the target channel.

The customer must add the platform bot as admin to the target channel. No source channels are needed.

## Free-Tier Limits

This is a low-scale v1 design:

- Supabase free tier stores data.
- JustRunMy free hosting may require timer resets.
- LTC polling uses free public APIs and should stay low frequency.
- RSS/API sources may rate-limit or change formats.

## Local Development

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
python saas_app.py
```

## Tests

```bash
pytest
```

Tests cover filtering, rewriting, posting retry behavior, RSS parsing, and LTC invoice matching.
