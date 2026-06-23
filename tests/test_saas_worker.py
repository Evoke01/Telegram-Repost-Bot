from datetime import datetime, timedelta, timezone

import pytest

from saas_worker import _add_month_iso, _post_due, activate_subscription


class FakeDb:
    def __init__(self) -> None:
        self.subscriptions = []
        self.users = []
        self.referral_ledger = []
        self.inserts = []
        self.updates = []

    async def select(self, table, filters=None, **kwargs):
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
        rows = getattr(self, table)
        row = {"id": f"{table}-1", **payload}
        rows.append(row)
        return row

    async def update(self, table, filters, payload):
        self.updates.append((table, filters, payload))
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


def test_format_expiry() -> None:
    from management_bot import _format_expiry
    assert _format_expiry("") == ""
    assert _format_expiry("invalid") == ""
    assert _format_expiry("2026-06-23T15:00:00Z") == "23 Jun 2026"
    assert _format_expiry("2026-12-05T08:30:00+00:00") == "05 Dec 2026"
