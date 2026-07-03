from decimal import Decimal

from payments import (
    build_invoice_quote,
    find_matching_ltc_payment,
    find_matching_usdt_trc20_payment,
    unique_crypto_suffix,
)
from plans import get_plan


def test_unique_ltc_suffix_is_stable_and_small() -> None:
    suffix = unique_crypto_suffix(12345, "LTC")

    assert suffix == unique_crypto_suffix(12345, "LTC")
    assert Decimal("0.00001000") <= suffix <= Decimal("0.00009999")


def test_build_invoice_quote_adds_unique_amount() -> None:
    quote = build_invoice_quote(
        get_plan("basic"),
        Decimal("100"),
        user_id=12345,
        expiry_minutes=60,
    )

    assert quote.usd_amount == Decimal("1.0")
    assert quote.crypto_amount > Decimal("0.01")


def test_build_invoice_quote_supports_credit_adjusted_usd() -> None:
    quote = build_invoice_quote(
        get_plan("basic"),
        Decimal("100"),
        user_id=12345,
        expiry_minutes=60,
        usd_override=Decimal("4.50"),
    )

    assert quote.usd_amount == Decimal("4.50")
    assert Decimal("0.045") < quote.crypto_amount < Decimal("0.046")


def test_build_invoice_quote_rejects_zero_price() -> None:
    import pytest

    with pytest.raises(ValueError, match="crypto_usd_price"):
        build_invoice_quote(
            get_plan("basic"),
            Decimal("0"),
            user_id=12345,
            expiry_minutes=60,
        )


def test_build_invoice_quote_preserves_ton_nine_decimal_precision() -> None:
    quote = build_invoice_quote(
        get_plan("basic"),
        Decimal("2"),
        user_id=12345,
        expiry_minutes=60,
        asset="TON",
    )

    assert quote.crypto_amount.as_tuple().exponent == -9


def test_find_matching_payment_requires_confirmations_and_exact_amount() -> None:
    txs = [
        {
            "hash": "abc",
            "confirmations": 2,
            "outputs": [{"addresses": ["ltc-wallet"], "value": 12345678}],
        }
    ]

    assert find_matching_ltc_payment(txs, "ltc-wallet", Decimal("0.12345678"), 2) == {
        "tx_hash": "abc",
        "confirmations": 2,
        "amount_crypto": "0.12345678",
    }
    assert find_matching_ltc_payment(txs, "ltc-wallet", Decimal("0.12345678"), 3) is None


def test_find_matching_usdt_uses_integer_units_without_float_rounding() -> None:
    txs = [
        {
            "contract_address": "tr7nhqjekqxgtci8q8zy4pl8otszgjlj6t",
            "confirmed": True,
            "to_address": "WalletAddress",
            "quant": "123456789012345678",
            "transaction_id": "usdt-tx",
        }
    ]

    assert find_matching_usdt_trc20_payment(
        txs,
        "walletaddress",
        Decimal("123456789012.345678"),
    ) == {
        "tx_hash": "usdt-tx",
        "confirmations": 1,
        "amount_crypto": "123456789012.345678",
    }
