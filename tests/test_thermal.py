from datetime import datetime, timedelta, timezone

from airpatrol_remote.thermal import apply_decision_to_state, estimate_room_temp


def test_trust_sensor_when_off():
    out = estimate_room_temp(sensor_c=11.0, unit_on=False, state={})
    assert out["effective_c"] == 11.0
    assert out["source"] == "sensor_trusted_off"
    assert out["state"]["last_trusted_temp_c"] == 11.0


def test_reject_sensor_spike_while_heating():
    start = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    now = start + timedelta(minutes=30)
    state = {
        "last_trusted_temp_c": 13.0,
        "heat_started_at": start.isoformat(),
        "temp_at_heat_start_c": 13.0,
        "last_mode": "heat",
    }
    out = estimate_room_temp(
        sensor_c=24.0,
        unit_on=True,
        state=state,
        now=now,
        heat_rise_c_per_hour=1.5,
    )
    # 13 + 1.5 * 0.5 = 13.75
    assert abs(out["estimated_c"] - 13.75) < 0.01
    assert abs(out["effective_c"] - 13.75) < 0.01
    assert out["source"] == "estimated_while_heating"


def test_off_settle_keeps_trusted_after_heat():
    changed = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
    now = changed + timedelta(minutes=10)
    state = {
        "last_trusted_temp_c": 13.0,
        "last_change_at": changed.isoformat(),
        "last_mode": "off",
    }
    out = estimate_room_temp(
        sensor_c=22.0, unit_on=False, state=state, now=now
    )
    assert out["effective_c"] == 13.0
    assert out["source"] == "trusted_during_off_settle"


def test_apply_heat_does_not_get_wiped_by_pre_apply_thermal_snapshot():
    """Thermal pass sees unit still off; apply must still record heat start."""
    thermal = estimate_room_temp(
        sensor_c=10.2,
        unit_on=False,
        state={"last_trusted_temp_c": 10.2, "last_mode": "off"},
    )
    assert thermal["state"].get("last_mode") == "off"
    out = apply_decision_to_state(
        {"last_trusted_temp_c": 10.2, "last_mode": "off"},
        unit_id="47176",
        decision={"action": "heat"},
        thermal=thermal,
        applied=True,
        sensor_c=10.2,
    )
    assert out["last_mode"] == "heat"
    assert out["heat_started_at"]
    assert out["temp_at_heat_start_c"] == 10.2
    assert out["last_trusted_temp_c"] == 10.2

