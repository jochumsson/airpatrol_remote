import asyncio

import pytest
from airpatrol.api import AirPatrolError

from airpatrol_remote.client import _backoff_seconds, _with_retries


def test_backoff_is_spaced_and_capped():
    assert _backoff_seconds(0, 5.0, 20.0) == 5.0
    assert _backoff_seconds(1, 5.0, 20.0) == 10.0
    assert _backoff_seconds(2, 5.0, 20.0) == 20.0
    assert _backoff_seconds(3, 5.0, 20.0) == 20.0


def test_retries_transient_502_then_succeeds():
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise AirPatrolError("Failed to fetch climate data: 502")
        return {"ok": True}

    result = asyncio.run(
        _with_retries(flaky, attempts=3, base_delay_s=0.01, max_delay_s=0.02)
    )
    assert result == {"ok": True}
    assert calls["n"] == 3


def test_stops_after_few_attempts():
    calls = {"n": 0}

    async def always_502():
        calls["n"] += 1
        raise AirPatrolError("Failed to fetch climate data: 502")

    with pytest.raises(AirPatrolError, match="502"):
        asyncio.run(
            _with_retries(always_502, attempts=3, base_delay_s=0.01, max_delay_s=0.02)
        )
    assert calls["n"] == 3


def test_does_not_retry_non_transient():
    async def hard_fail():
        raise AirPatrolError("Failed to fetch climate data: 400")

    with pytest.raises(AirPatrolError, match="400"):
        asyncio.run(
            _with_retries(hard_fail, attempts=3, base_delay_s=0.01, max_delay_s=0.02)
        )
