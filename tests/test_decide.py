from airpatrol_remote.decide import decide_action


def test_hard_floor_heats_even_when_price_high():
    status = {"room_temp_c": 9.5, "mode": "off", "target_temp_c": None}
    d = decide_action(status, price_sek_per_kwh=2.5, floor_c=10, maintain_c=12)
    assert d["action"] == "heat"
    assert d["power"] == "on"
    assert d["target_temp_c"] == 20.0
    assert "below_floor" in d["reasons"]


def test_at_maintain_turns_off():
    status = {"room_temp_c": 12.2, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(status, price_sek_per_kwh=0.5, floor_c=10, maintain_c=12)
    assert d["action"] == "off"
    assert d["power"] == "off"


def test_at_maintain_leave_when_already_off():
    status = {"room_temp_c": 13.0, "mode": "off"}
    d = decide_action(status, price_sek_per_kwh=0.5)
    assert d["action"] == "leave"


def test_between_floor_and_maintain_heats_when_price_low():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(
        status,
        price_sek_per_kwh=0.7,
        floor_c=10,
        maintain_c=12,
        price_low_below_sek=1.0,
        price_high_above_sek=1.5,
    )
    assert d["action"] == "heat"
    assert d["target_temp_c"] == 20.0


def test_between_floor_and_maintain_no_heat_when_price_high():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(
        status,
        price_sek_per_kwh=2.0,
        floor_c=10,
        maintain_c=12,
        price_low_below_sek=1.0,
        price_high_above_sek=1.5,
    )
    assert d["action"] == "leave"
    assert "no_heat" in d["reasons"]


def test_price_high_stops_existing_heat_above_floor():
    status = {"room_temp_c": 11.0, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        price_sek_per_kwh=2.0,
        floor_c=10,
        maintain_c=12,
        price_high_above_sek=1.5,
        last_mode_change_minutes_ago=60,
        min_on_minutes=45,
    )
    assert d["action"] == "off"


def test_min_on_guard_keeps_heat():
    status = {"room_temp_c": 12.5, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        price_sek_per_kwh=0.5,
        floor_c=10,
        maintain_c=12,
        last_mode_change_minutes_ago=10,
        min_on_minutes=45,
    )
    assert d["action"] == "leave"
    assert "min_on_guard" in d["reasons"]


def test_mid_price_does_not_start_heat_in_maintain_band():
    status = {"room_temp_c": 11.0, "mode": "off"}
    d = decide_action(
        status,
        price_sek_per_kwh=1.2,
        price_low_below_sek=1.0,
        price_high_above_sek=1.5,
    )
    assert d["action"] == "leave"
