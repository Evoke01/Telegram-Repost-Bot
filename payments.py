import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any

import httpx

from plans import Plan


LTC_DECIMALS = Decimal("0.00000001")


@dataclass(frozen=True)
class InvoiceQuote:
    usd_amount: Decimal
    ltc_amount: Decimal
    expires_at: datetime


async def fetch_ltc_usd_price() -> Decimal:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "litecoin", "vs_currencies": "usd"},
        )
    response.raise_for_status()
    price = response.json()["litecoin"]["usd"]
    return Decimal(str(price))


def build_invoice_quote(
    plan: Plan,
    ltc_usd_price: Decimal,
    user_id: int,
    expiry_minutes: int,
    usd_override: Decimal | None = None,
) -> InvoiceQuote:
    usd_amount = Decimal(str(usd_override)) if usd_override is not None else Decimal(str(plan.monthly_usd))
    base_ltc = usd_amount / ltc_usd_price
    unique_suffix = unique_ltc_suffix(user_id)
    ltc_amount = (base_ltc + unique_suffix).quantize(LTC_DECIMALS, rounding=ROUND_DOWN)
    return InvoiceQuote(
        usd_amount=usd_amount,
        ltc_amount=ltc_amount,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=expiry_minutes),
    )


def unique_ltc_suffix(user_id: int) -> Decimal:
    digest = hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()
    suffix_int = int(digest[:6], 16) % 9000 + 1000
    return Decimal(suffix_int) * Decimal("0.00000001")


async def fetch_ltc_address_transactions(address: str) -> list[dict[str, Any]]:
    if not address:
        return []
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(f"https://api.blockcypher.com/v1/ltc/main/addrs/{address}/full")
    response.raise_for_status()
    return response.json().get("txs", [])


def find_matching_payment(
    txs: list[dict[str, Any]],
    wallet_address: str,
    expected_ltc: Decimal | str,
    confirmations_required: int,
) -> dict[str, Any] | None:
    expected_ltc = Decimal(str(expected_ltc))
    expected_sats = int((expected_ltc / LTC_DECIMALS).to_integral_value())
    for tx in txs:
        confirmations = int(tx.get("confirmations") or 0)
        if confirmations < confirmations_required:
            continue
        for output in tx.get("outputs", []):
            addresses = output.get("addresses") or []
            if wallet_address not in addresses:
                continue
            if int(output.get("value") or 0) == expected_sats:
                return {
                    "tx_hash": tx.get("hash"),
                    "confirmations": confirmations,
                    "amount_ltc": str(expected_ltc),
                }
    return None
