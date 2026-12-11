from airpatrol_remote.decide import decide_action


def test_hard_floor_heats_even_when_price_high():
    status = {"room_temp_c": 8.5, "mode": "off", "target_temp_c": None}
    d = decide_action(status, price_band="high", floor_c=9, maintain_c=14)
    assert d["action"] == "heat"
    assert d["power"] == "on"
    assert d["target_temp_c"] == 20.0
    assert "at_or_below_floor" in d["reasons"]


def test_hard_floor_heats_at_exactly_floor():
    # Must not wait until below 9°C — at 9.0 start frost heat.
    status = {"room_temp_c": 9.0, "mode": "off"}
    d = decide_action(
        status,
        price_band="high",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
        last_mode_change_minutes_ago=180,
    )
    assert d["action"] == "heat"
    assert "at_or_below_floor" in d["reasons"]


def test_hard_floor_bypasses_min_off_guard():
    # Just turned off; room already at floor — frost must not wait 120 min.
    status = {"room_temp_c": 8.8, "mode": "off"}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
        last_mode_change_minutes_ago=10,
        min_off_minutes=120,
    )
    assert d["action"] == "heat"
    assert "floor_overrides_min_off" in d["reasons"]
    assert "min_off_guard" not in d["reasons"]


def test_just_above_floor_stays_off_when_price_high():
    status = {"room_temp_c": 9.1, "mode": "off"}
    d = decide_action(
        status,
        price_band="high",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
        last_mode_change_minutes_ago=180,
    )
    assert d["action"] == "leave"
    assert "no_heat" in d["reasons"]


def test_at_maintain_turns_off():
    status = {"room_temp_c": 14.2, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(status, price_band="low", floor_c=9, maintain_c=14)
    assert d["action"] == "off"
    assert d["power"] == "off"


def test_at_maintain_leave_when_already_off():
    status = {"room_temp_c": 14.5, "mode": "off"}
    d = decide_action(status, price_band="low")
    assert d["action"] == "leave"


def test_below_reheat_heats_when_price_low():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
    )
    assert d["action"] == "heat"
    assert d["target_temp_c"] == 20.0


def test_hysteresis_hold_off_between_reheat_and_maintain():
    # Last night's chatter case: 13.6°C, price low, unit off → must NOT restart.
    status = {"room_temp_c": 13.6, "mode": "off"}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
        last_mode_change_minutes_ago=180,
    )
    assert d["action"] == "leave"
    assert "hysteresis_hold_off" in d["reasons"]


def test_hysteresis_continues_existing_heat_until_maintain():
    status = {"room_temp_c": 13.2, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
        last_mode_change_minutes_ago=180,
    )
    assert d["action"] == "leave"
    assert "continue_existing_heat" in d["reasons"]


def test_below_reheat_no_heat_when_price_high():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(
        status,
        price_band="high",
        floor_c=9,
        maintain_c=14,
        reheat_c=12,
    )
    assert d["action"] == "leave"
    assert "no_heat" in d["reasons"]


def test_hysteresis_upper_and_lower_are_independent():
    # Wider band: off at 15°C, restart only below 11°C.
    status = {"room_temp_c": 12.5, "mode": "off"}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=15,
        reheat_c=11,
        last_mode_change_minutes_ago=180,
    )
    assert d["action"] == "leave"
    assert "hysteresis_hold_off" in d["reasons"]

    status_cold = {"room_temp_c": 10.5, "mode": "off"}
    d2 = decide_action(
        status_cold,
        price_band="low",
        floor_c=9,
        maintain_c=15,
        reheat_c=11,
        last_mode_change_minutes_ago=180,
    )
    assert d2["action"] == "heat"


def test_price_high_stops_existing_heat_above_floor():
    status = {"room_temp_c": 11.0, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        price_band="high",
        floor_c=9,
        maintain_c=14,
        last_mode_change_minutes_ago=60,
        min_on_minutes=45,
    )
    assert d["action"] == "off"


def test_min_on_guard_keeps_heat():
    status = {"room_temp_c": 14.5, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        last_mode_change_minutes_ago=10,
        min_on_minutes=45,
    )
    assert d["action"] == "leave"
    assert "min_on_guard" in d["reasons"]


def test_mid_price_does_not_start_heat_in_maintain_band():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(status, price_band="mid")
    assert d["action"] == "leave"


def test_heating_sensor_spike_does_not_stop_at_maintain():
    from datetime import datetime, timedelta, timezone

    # 30 min heat from 11°C at 1.5°C/h => ~11.75 effective, sensor 24.
    status = {"room_temp_c": 24.0, "mode": "heat", "target_temp_c": 20.0}
    state = {
        "last_trusted_temp_c": 11.0,
        "temp_at_heat_start_c": 11.0,
        "heat_started_at": (
            datetime.now(timezone.utc) - timedelta(minutes=30)
        ).isoformat(),
        "last_mode": "heat",
    }
    d = decide_action(
        status,
        price_band="low",
        floor_c=9,
        maintain_c=14,
        state=state,
        heat_rise_c_per_hour=1.5,
        last_mode_change_minutes_ago=30,
    )
    assert d["thermal"]["effective_c"] < 14.0
    assert d["action"] in {"leave", "heat"}
    assert d["action"] != "off"
