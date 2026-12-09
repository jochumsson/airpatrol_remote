from airpatrol_remote.decide import decide_action


def test_heat_when_cold():
    status = {"room_temp_c": 16.0, "mode": "off", "target_temp_c": None}
    d = decide_action(status, heat_below_c=18.0, target_temp_c=20.0)
    assert d["action"] == "heat"
    assert d["mode"] == "heat"
    assert d["target_temp_c"] == 20.0


def test_leave_when_warm_and_off():
    status = {"room_temp_c": 21.0, "mode": "off"}
    d = decide_action(status)
    assert d["action"] == "leave"


def test_off_when_warm_and_heating():
    status = {"room_temp_c": 21.0, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(status)
    assert d["action"] == "off"
    assert d["power"] == "off"


def test_min_on_guard():
    status = {"room_temp_c": 19.0, "mode": "heat", "target_temp_c": 20.0}
    d = decide_action(
        status,
        heat_below_c=18.0,
        last_mode_change_minutes_ago=10,
        min_on_minutes=45,
    )
    assert d["action"] == "leave"
