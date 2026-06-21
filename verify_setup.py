"""
Verify that all required Supabase tables exist and the config is valid.
Run: python verify_setup.py
"""
import asyncio
import sys
import os

# Force UTF-8 output on Windows so checkmarks render properly
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient, SupabaseError

REQUIRED_TABLES = [
    "users",
    "automation_configs",
    "invoices",
    "subscriptions",
    "referral_ledger",
    "posted_items",
]


async def main() -> None:
    print("=" * 50)
    print("  FineClaim SaaS – Setup Verifier")
    print("=" * 50)
    errors: list[str] = []

    # ── 1. Config ────────────────────────────────────
    print("\n[1/3] Loading config …")
    try:
        settings = load_saas_settings()
        print("  ✔ Config loaded successfully")
        print(f"  · Supabase URL: {settings.supabase_url}")
        print(f"  · Groq model:   {settings.groq_model}")
        print(f"  · Posts/day:    {settings.default_posts_per_day}")
        print(f"  · Categories:   {', '.join(settings.category_feeds.keys())}")
        if settings.ltc_wallet_address:
            print(f"  · LTC wallet:   {settings.ltc_wallet_address[:10]}…")
        else:
            print("  ⚠ LTC_WALLET_ADDRESS not set (payments disabled)")
    except Exception as exc:
        errors.append(f"Config: {exc}")
        print(f"  ✗ {exc}")
        _summary(errors)
        return

    # ── 2. Supabase connectivity ─────────────────────
    print("\n[2/3] Testing Supabase connectivity …")
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    try:
        # A lightweight read to confirm the project is reachable
        await db._request("GET", "users", params={"select": "id", "limit": "0"})
        print("  ✔ Supabase reachable (REST API)")
    except SupabaseError as exc:
        if "404" in str(exc) or "does not exist" in str(exc).lower():
            print("  ✗ Supabase reachable but 'users' table missing (schema not applied)")
        else:
            print(f"  ✗ Supabase error: {exc}")
        errors.append(f"Supabase connectivity: {exc}")
    except Exception as exc:
        errors.append(f"Supabase connectivity: {exc}")
        print(f"  ✗ {exc}")

    # ── 3. Tables ────────────────────────────────────
    print("\n[3/3] Checking required tables …")
    missing: list[str] = []
    present: list[str] = []
    for table in REQUIRED_TABLES:
        try:
            await db._request("GET", table, params={"select": "id", "limit": "0"})
            present.append(table)
            print(f"  ✔ {table}")
        except SupabaseError:
            missing.append(table)
            print(f"  ✗ {table} — MISSING")
        except Exception as exc:
            missing.append(table)
            print(f"  ✗ {table} — {exc}")

    if missing:
        errors.append(f"Missing tables: {', '.join(missing)}")
        print(f"\n⚠  {len(missing)} table(s) missing. Run the schema SQL in Supabase:")
        print("   1. Open https://supabase.com/dashboard → your project → SQL Editor")
        print("   2. Paste the contents of  supabase/schema.sql")
        print("   3. Click  Run")
        print("   4. Re-run this script to verify")

    _summary(errors)


def _summary(errors: list[str]) -> None:
    print("\n" + "=" * 50)
    if errors:
        print(f"  RESULT: {len(errors)} issue(s) found")
        for e in errors:
            print(f"    • {e}")
        sys.exit(1)
    else:
        print("  RESULT: All checks passed ✔")
        print("  You can now run:  python saas_app.py")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
