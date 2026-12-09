import asyncio

import pytest
from airpatrol.api import AirPatrolError

from airpatrol_remote.client import _with_retries


def test_retries_transient_502_then_succeeds():
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise AirPatrolError("Failed to fetch climate data: 502")
        return {"ok": True}

    result = asyncio.run(_with_retries(flaky, retries=5, delay_s=0.01))
    assert result == {"ok": True}
    assert calls["n"] == 3


def test_does_not_retry_non_transient():
    async def hard_fail():
        raise AirPatrolError("Failed to fetch climate data: 400")

    with pytest.raises(AirPatrolError, match="400"):
        asyncio.run(_with_retries(hard_fail, retries=3, delay_s=0.01))
