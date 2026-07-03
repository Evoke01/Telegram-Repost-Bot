import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any

import httpx

from plans import Plan


USDT_TRC20_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

DECIMALS = {
    "LTC": Decimal("0.00000001"),
    "TON": Decimal("0.000000001"),
    "USDT": Decimal("0.000001")
}


@dataclass(frozen=True)
class InvoiceQuote:
    usd_amount: Decimal
    crypto_amount: Decimal
    expires_at: datetime


async def fetch_crypto_usd_price(asset: str) -> Decimal:
    if asset.upper() == "USDT":
        return Decimal("1.00")
        
    asset_id = {
        "LTC": "litecoin",
        "TON": "the-open-network"
    }.get(asset.upper(), "litecoin")
    
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": asset_id, "vs_currencies": "usd"},
        )
    response.raise_for_status()
    price = response.json()[asset_id]["usd"]
    return Decimal(str(price))


def unique_crypto_suffix(user_id: int, asset: str) -> Decimal:
    digest = hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()
    suffix_int = int(digest[:6], 16) % 9000 + 1000
    
    if asset.upper() == "USDT":
        return Decimal(suffix_int) * Decimal("0.000001")
    elif asset.upper() == "TON":
        return Decimal(suffix_int) * Decimal("0.000000001")
    else:  # LTC
        return Decimal(suffix_int) * Decimal("0.00000001")


def build_invoice_quote(
    plan: Plan,
    crypto_usd_price: Decimal,
    user_id: int,
    expiry_minutes: int,
    asset: str = "LTC",
    usd_override: Decimal | None = None,
) -> InvoiceQuote:
    crypto_usd_price = Decimal(str(crypto_usd_price))
    if crypto_usd_price <= 0:
        raise ValueError("crypto_usd_price must be greater than zero")

    usd_amount = Decimal(str(usd_override)) if usd_override is not None else Decimal(str(plan.monthly_usd))
    base_crypto = usd_amount / crypto_usd_price
    unique_suffix = unique_crypto_suffix(user_id, asset)
    
    decimals = DECIMALS.get(asset.upper(), Decimal("0.00000001"))
    crypto_amount = (base_crypto + unique_suffix).quantize(decimals, rounding=ROUND_DOWN)
    
    return InvoiceQuote(
        usd_amount=usd_amount,
        crypto_amount=crypto_amount,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=expiry_minutes),
    )


# ─── Litecoin Checker ───
async def fetch_ltc_address_transactions(address: str) -> list[dict[str, Any]]:
    if not address:
        return []
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(f"https://api.blockcypher.com/v1/ltc/main/addrs/{address}/full")
    response.raise_for_status()
    return response.json().get("txs", [])


def find_matching_ltc_payment(
    txs: list[dict[str, Any]],
    wallet_address: str,
    expected_ltc: Decimal | str,
    confirmations_required: int,
) -> dict[str, Any] | None:
    expected_ltc = Decimal(str(expected_ltc))
    expected_sats = int((expected_ltc / DECIMALS["LTC"]).to_integral_value())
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
                    "amount_crypto": str(expected_ltc),
                }
    return None


# ─── Toncoin Checker ───
async def fetch_ton_address_transactions(address: str) -> list[dict[str, Any]]:
    if not address:
        return []
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            "https://toncenter.com/api/v2/getTransactions",
            params={"address": address, "limit": "20"}
        )
    if response.status_code != 200:
        return []
    return response.json().get("result", [])


def find_matching_ton_payment(
    txs: list[dict[str, Any]],
    wallet_address: str,
    expected_ton: Decimal | str,
) -> dict[str, Any] | None:
    expected_ton = Decimal(str(expected_ton))
    expected_nanoton = int((expected_ton * Decimal("1000000000")).to_integral_value())
    for tx in txs:
        in_msg = tx.get("in_msg")
        if not in_msg:
            continue
        dest = in_msg.get("destination")
        if not dest or dest.strip().lower() != wallet_address.strip().lower():
            continue
        value = int(in_msg.get("value") or 0)
        if value == expected_nanoton:
            return {
                "tx_hash": tx.get("transaction_id", {}).get("hash"),
                "confirmations": 1,
                "amount_crypto": str(expected_ton),
            }
    return None


# ─── USDT TRC-20 Checker ───
async def fetch_usdt_trc20_transactions(address: str) -> list[dict[str, Any]]:
    if not address:
        return []
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            "https://apilist.tronscanapi.com/api/token_trc20/transfers",
            params={"limit": "20", "toAddress": address}
        )
    if response.status_code != 200:
        return []
    return response.json().get("token_transfers", [])


def find_matching_usdt_trc20_payment(
    txs: list[dict[str, Any]],
    wallet_address: str,
    expected_usdt: Decimal | str,
) -> dict[str, Any] | None:
    expected_usdt = Decimal(str(expected_usdt))
    expected_units = int((expected_usdt * Decimal("1000000")).to_integral_value())
    for tx in txs:
        contract = tx.get("contract_address")
        if not contract or contract.strip().lower() != USDT_TRC20_CONTRACT.lower():
            continue
        confirmed = tx.get("confirmed")
        if confirmed is False:
            continue
        to_addr = tx.get("to_address")
        if not to_addr or to_addr.strip().lower() != wallet_address.strip().lower():
            continue
        try:
            quant = int(Decimal(str(tx.get("quant") or "0")))
        except (ValueError, ArithmeticError):
            continue
        if quant == expected_units:
            return {
                "tx_hash": tx.get("transaction_id"),
                "confirmations": 1,
                "amount_crypto": str(expected_usdt),
            }
    return None
