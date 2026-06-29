from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    monthly_usd: float
    max_channels: int
    posts_per_day: int
    referral_commission_pct: float


PLANS = {
    "free": Plan(
        code="free",
        name="Free",
        monthly_usd=0.0,
        max_channels=1,
        posts_per_day=3,
        referral_commission_pct=0.0,
    ),
    "basic": Plan(
        code="basic",
        name="Basic",
        monthly_usd=1.0,
        max_channels=1,
        posts_per_day=3,
        referral_commission_pct=20.0,
    ),
    "pro": Plan(
        code="pro",
        name="Pro",
        monthly_usd=19.0,
        max_channels=3,
        posts_per_day=10,
        referral_commission_pct=25.0,
    ),
}


def get_plan(code: str) -> Plan:
    try:
        return PLANS[code.lower()]
    except KeyError as exc:
        raise ValueError(f"Unknown plan: {code}") from exc
