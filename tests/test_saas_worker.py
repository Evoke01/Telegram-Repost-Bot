from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from saas_worker import (
    _add_month_iso,
    _post_due,
    activate_subscription,
    check_pending_crypto_invoices,
    run_due_category_posts,
)
from config_saas import SaasSettings
from plans import get_plan


class FakeDb:
    def __init__(self) -> None:
        self.subscriptions = []
        self.users = []
        self.referral_ledger = []
        self.automation_configs = []
        self.invoices = []
        self.posted_items = []
        self.inserts = []
        self.updates = []

    async def select(self, table, filters=None, **kwargs):
        if not hasattr(self, table):
            setattr(self, table, [])
        rows = getattr(self, table)
        filters = filters or {}
        matched = [
            row for row in rows
            if all(row.get(key) == value for key, value in filters.items())
        ]
        limit = kwargs.get("limit")
        return matched[:limit] if limit else matched

    async def insert(self, table, payload):
        self.inserts.append((table, payload))
        if not hasattr(self, table):
            setattr(self, table, [])
        rows = getattr(self, table)
        row = {"id": f"{table}-{len(rows) + 1}", **payload}
        rows.append(row)
        return row

    async def update(self, table, filters, payload):
        self.updates.append((table, filters, payload))
        if not hasattr(self, table):
            setattr(self, table, [])
        rows = getattr(self, table)
        updated = []
        for row in rows:
            if all(row.get(key) == value for key, value in filters.items()):
                row.update(payload)
                updated.append(row)
        return updated


def test_post_due_respects_posts_per_day_interval() -> None:
    now = datetime.now(timezone.utc)

    assert _post_due({"posts_per_day": 3, "last_posted_at": None}) is True
    assert _post_due({
        "posts_per_day": 3,
        "last_posted_at": (now - timedelta(hours=1)).isoformat(),
    }) is False
    assert _post_due({
        "posts_per_day": 3,
        "last_posted_at": (now - timedelta(hours=9)).isoformat(),
    }) is True


def test_add_month_handles_december_rollover() -> None:
    start = datetime(2026, 12, 31, tzinfo=timezone.utc)

    assert _add_month_iso(start).startswith("2027-01-31")


@pytest.mark.asyncio
async def test_activate_subscription_extends_existing_active_subscription() -> None:
    db = FakeDb()
    current_expiry = datetime.now(timezone.utc) + timedelta(days=10)
    db.subscriptions.append({
        "id": "sub-1",
        "telegram_user_id": 42,
        "status": "active",
        "expires_at": current_expiry.isoformat(),
    })
    db.users.append({"telegram_user_id": 42})

    await activate_subscription(db, {
        "id": "invoice-1",
        "telegram_user_id": 42,
        "plan_code": "basic",
        "usd_amount": "9.0",
    })

    assert not any(table == "subscriptions" for table, _ in db.inserts)
    assert db.updates[0][0] == "subscriptions"
    assert db.updates[0][1] == {"id": "sub-1"}


@pytest.mark.asyncio
async def test_check_pending_crypto_invoices_does_not_reuse_paid_tx_hash() -> None:
    db = FakeDb()
    now = datetime.now(timezone.utc)
    db.users.extend([
        {"telegram_user_id": 111},
        {"telegram_user_id": 222},
    ])
    db.invoices.extend([
        {
            "id": "paid-invoice",
            "telegram_user_id": 111,
            "plan_code": "basic",
            "usd_amount": "1.0",
            "crypto_asset": "LTC",
            "crypto_amount": "0.12345678",
            "status": "paid",
            "tx_hash": "already-used",
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        },
        {
            "id": "pending-invoice",
            "telegram_user_id": 222,
            "plan_code": "basic",
            "usd_amount": "1.0",
            "crypto_asset": "LTC",
            "crypto_amount": "0.12345678",
            "status": "pending",
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        },
    ])
    settings = SaasSettings(
        platform_bot_token="token",
        supabase_url="https://xyz.supabase.co",
        supabase_service_role_key="key",
        groq_api_key="groq",
        ltc_wallet_address="ltc-wallet",
    )
    txs = [
        {
            "hash": "already-used",
            "confirmations": 2,
            "outputs": [{"addresses": ["ltc-wallet"], "value": 12345678}],
        }
    ]

    with patch("saas_worker.fetch_ltc_address_transactions", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = txs
        await check_pending_crypto_invoices(settings, db)

    assert db.invoices[1]["status"] == "pending"
    assert not db.subscriptions


def test_format_expiry() -> None:
    from management_bot import _format_expiry
    assert _format_expiry("") == ""
    assert _format_expiry("invalid") == ""
    assert _format_expiry("2026-06-23T15:00:00Z") == "23 Jun 2026"
    assert _format_expiry("2026-12-05T08:30:00+00:00") == "05 Dec 2026"


@pytest.mark.asyncio
async def test_run_due_category_posts_free_vs_paid() -> None:
    db = FakeDb()

    # User 1: Active Pro subscription
    db.subscriptions.append({
        "telegram_user_id": 111,
        "plan_code": "pro",
        "status": "active",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
    })
    # Config for User 1: 3 channels connected, custom branding
    db.automation_configs.append({
        "id": "conf-111",
        "telegram_user_id": 111,
        "target_channel": "@chan1,@chan2,@chan3",
        "category": "crypto",
        "posts_per_day": 10,
        "branding_text": "Custom Brand 111",
        "enabled": True,
        "last_posted_at": None,
    })

    # User 2: No active subscription (Free tier fallback)
    # Config for User 2: 2 channels connected, custom branding (should be ignored/forced to free branding)
    db.automation_configs.append({
        "id": "conf-222",
        "telegram_user_id": 222,
        "target_channel": "@chan4,@chan5",
        "category": "crypto",
        "posts_per_day": 3,
        "branding_text": "Custom Brand 222",
        "enabled": True,
        "last_posted_at": None,
    })

    db.posted_items = []

    settings = SaasSettings(
        platform_bot_token="token",
        supabase_url="https://xyz.supabase.co",
        supabase_service_role_key="key",
        groq_api_key="groq",
    )

    poster = MagicMock()
    poster.post = AsyncMock()

    rewriter = MagicMock()
    rewriter.rewrite_text = AsyncMock(return_value="Rewritten article news")

    # Mock fetch_category_items to return a single item
    from content_sources import ContentItem
    mock_item = ContentItem(
        title="Bitcoin hits new high",
        summary="Bitcoin is trading at high price.",
        url="https://coindesk.com/btc",
        category="crypto",
        fingerprint="btc-fingerprint",
        image_url=None,
    )

    with patch("saas_worker.fetch_category_items", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = [mock_item]

        await run_due_category_posts(settings, db, poster, rewriter, None)

        # Verify poster.post calls
        # User 1 has Pro plan: max_channels=3, so posts to all 3 channels, uses custom branding
        # User 2 has Free plan: max_channels=1, so posts to only 1 channel (@chan4), uses forced Free branding

        # Total post calls should be 4 (3 for User 1, 1 for User 2)
        assert poster.post.call_count == 4

        # Inspect calls
        calls = poster.post.call_args_list
        user1_calls = [c for c in calls if c[0][0] in ("@chan1", "@chan2", "@chan3")]
        user2_calls = [c for c in calls if c[0][0] in ("@chan4", "@chan5")]

        assert len(user1_calls) == 3
        assert len(user2_calls) == 1
        assert user2_calls[0][0][0] == "@chan4"  # Only the first channel

        # Verify branding
        # User 1 custom branding
        assert "Custom Brand 111" in user1_calls[0][0][1]

        # User 2 forced Free branding
        assert "Powered by @Axoraopsbot" in user2_calls[0][0][1]
        assert "Custom Brand 222" not in user2_calls[0][0][1]


@pytest.mark.asyncio
async def test_run_due_category_posts_none_branding() -> None:
    db = FakeDb()

    # User 1: Active Pro subscription, branding_text set to 'none'
    db.subscriptions.append({
        "telegram_user_id": 111,
        "plan_code": "pro",
        "status": "active",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
    })
    db.automation_configs.append({
        "id": "conf-111",
        "telegram_user_id": 111,
        "target_channel": "@chan1",
        "category": "crypto",
        "posts_per_day": 10,
        "branding_text": "none",
        "enabled": True,
        "last_posted_at": None,
    })

    db.posted_items = []

    settings = SaasSettings(
        platform_bot_token="token",
        supabase_url="https://xyz.supabase.co",
        supabase_service_role_key="key",
        groq_api_key="groq",
        default_branding_text="Platform Default Brand",
    )

    poster = MagicMock()
    poster.post = AsyncMock()

    rewriter = MagicMock()
    rewriter.rewrite_text = AsyncMock(return_value="Rewritten article news")

    from content_sources import ContentItem
    mock_item = ContentItem(
        title="Bitcoin hits new high",
        summary="Bitcoin is trading at high price.",
        url="https://coindesk.com/btc",
        category="crypto",
        fingerprint="btc-fingerprint",
        image_url=None,
    )

    with patch("saas_worker.fetch_category_items", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = [mock_item]

        await run_due_category_posts(settings, db, poster, rewriter, None)

        assert poster.post.call_count == 1
        post_text = poster.post.call_args[0][1]
        
        # Verify no branding is appended (neither default nor none)
        assert "Platform Default Brand" not in post_text
        assert "none" not in post_text
        assert post_text.endswith("Rewritten article news")
