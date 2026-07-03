create table if not exists users (
    id uuid primary key default gen_random_uuid(),
    telegram_user_id bigint unique not null,
    username text,
    referrer_telegram_user_id bigint,
    credit_usd numeric(12, 2) not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists automation_configs (
    id uuid primary key default gen_random_uuid(),
    telegram_user_id bigint not null references users(telegram_user_id) on delete cascade,
    target_channel text,
    category text,
    posts_per_day integer not null default 3,
    branding_text text not null default '',
    enabled boolean not null default true,
    show_source boolean not null default true,
    last_posted_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists invoices (
    id uuid primary key default gen_random_uuid(),
    telegram_user_id bigint not null references users(telegram_user_id) on delete cascade,
    plan_code text not null,
    usd_amount numeric(12, 2) not null,
    crypto_asset text not null default 'LTC',
    crypto_amount numeric(24, 9) not null,
    wallet_address text not null,
    status text not null default 'pending',
    tx_hash text,
    credit_applied_usd numeric(12, 2) not null default 0,
    expires_at timestamptz not null,
    paid_at timestamptz,
    created_at timestamptz not null default now()
);

create table if not exists subscriptions (
    id uuid primary key default gen_random_uuid(),
    telegram_user_id bigint not null references users(telegram_user_id) on delete cascade,
    plan_code text not null,
    status text not null default 'active',
    starts_at timestamptz not null,
    expires_at timestamptz not null,
    source_invoice_id uuid references invoices(id),
    created_at timestamptz not null default now()
);

create unique index if not exists subscriptions_one_active_user_idx
on subscriptions(telegram_user_id)
where status = 'active';

create table if not exists referral_ledger (
    id uuid primary key default gen_random_uuid(),
    referrer_telegram_user_id bigint not null,
    referred_telegram_user_id bigint not null,
    source_invoice_id uuid references invoices(id),
    credit_usd numeric(12, 2) not null,
    status text not null default 'credited',
    created_at timestamptz not null default now()
);

create table if not exists posted_items (
    id uuid primary key default gen_random_uuid(),
    telegram_user_id bigint not null references users(telegram_user_id) on delete cascade,
    category text not null,
    fingerprint text not null,
    source_url text,
    posted_at timestamptz not null default now(),
    unique (telegram_user_id, fingerprint)
);

alter table users enable row level security;
alter table automation_configs enable row level security;
alter table invoices enable row level security;
alter table subscriptions enable row level security;
alter table referral_ledger enable row level security;
alter table posted_items enable row level security;

create index if not exists invoices_status_idx on invoices(status, crypto_asset);
create unique index if not exists invoices_paid_tx_hash_unique_idx
on invoices(tx_hash)
where tx_hash is not null and status = 'paid';
create index if not exists subscriptions_active_idx on subscriptions(status, expires_at);
create index if not exists posted_items_user_fingerprint_idx on posted_items(telegram_user_id, fingerprint);

-- ─── Migrations for existing databases ────────────────────────────────────────
-- Run these once in your Supabase SQL editor if you already have an existing deployment:
--
-- ALTER TABLE automation_configs ADD COLUMN IF NOT EXISTS show_source boolean NOT NULL DEFAULT true;
-- ALTER TABLE invoices ALTER COLUMN crypto_amount TYPE numeric(24, 9);
-- CREATE UNIQUE INDEX IF NOT EXISTS invoices_paid_tx_hash_unique_idx
-- ON invoices(tx_hash)
-- WHERE tx_hash IS NOT NULL AND status = 'paid';
--
-- -- Migration for multi-channel per config:
-- ALTER TABLE automation_configs DROP CONSTRAINT IF EXISTS automation_configs_telegram_user_id_key;
-- ALTER TABLE automation_configs ADD CONSTRAINT automation_configs_user_channel_key UNIQUE(telegram_user_id, target_channel);
