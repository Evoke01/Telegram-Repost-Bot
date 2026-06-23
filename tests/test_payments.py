from decimal import Decimal

from payments import build_invoice_quote, find_matching_ltc_payment, unique_crypto_suffix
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

    assert quote.usd_amount == Decimal("9.0")
    assert quote.crypto_amount > Decimal("0.09")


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

