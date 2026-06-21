import pytest

from poster import Poster, _with_branding


class RetryAfterError(Exception):
    def __init__(self, seconds: float) -> None:
        super().__init__("Too many requests")
        self.seconds = seconds


class FakeClient:
    def __init__(self) -> None:
        self.calls = 0

    async def send_message(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            raise RetryAfterError(0)
        return {"ok": True}


@pytest.mark.asyncio
async def test_post_text_retries_after_rate_limit() -> None:
    sleeps = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    client = FakeClient()
    poster = Poster(
        client,
        "@fineclaim",
        post_delay_seconds=0,
        flood_wait_fallback_seconds=0,
        sleep_func=fake_sleep,
    )

    await poster.post_text("Bitcoin < $100K")

    assert client.calls == 2
    assert sleeps == [0, 0]


def test_with_branding_appends_footer() -> None:
    assert (
        _with_branding("JUST IN: Bitcoin moves", "Follow @FineClaim to stay updated.", 200)
        == "JUST IN: Bitcoin moves\n\nFollow @FineClaim to stay updated."
    )
