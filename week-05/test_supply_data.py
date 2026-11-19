"""Checks supply_mcp_server.py's data functions against the three sample supplier emails.
No API calls.

Run from week-05:  ..\\.venv\\Scripts\\python.exe test_supply_data.py
(also works with pytest, if it is installed)
"""

from supply_mcp_server import DataError, SupplyData

data = SupplyData()


def short(result):
    return {r["order_id"]: (r["units_short"], r["ship_day"], r["first_ship_day"], r["days_late"])
            for r in result["orders"] if not r["covered"]}


def scheduled(part_id):
    return [{"qty": s["qty"], "arrives_in_days": s["arrives_in_days"]}
            for s in data.get_part(part_id)["scheduled_shipments"]]


def test_current_schedule_covers_everything():
    for part_id in data.parts:
        assert short(data.check_coverage(part_id, scheduled(part_id))) == {}, part_id


def test_get_part_and_orders():
    p = data.get_part("mc-500")
    assert p["on_hand"] == 40
    assert p["scheduled_shipments"] == [{"po_number": "PO-7781", "qty": 400, "arrives_in_days": 5}]
    assert [m["product"] for m in p["used_in_products"]] == ["Commuter E", "Cargo E"]
    orders = data.get_orders_for_part("TR-29")["orders"]
    # Trail 29 takes two tires per bike; ship-day order
    assert [(o["order_id"], o["units_needed"]) for o in orders] == [
        ("O-1046", 160), ("O-1049", 80), ("O-1050", 60)]


def test_email_01_northgate_split_shipment():
    # 120 on the scheduled day (5), 280 three weeks later (26)
    r = data.check_coverage("MC-500", [{"qty": 120, "arrives_in_days": 5},
                                       {"qty": 280, "arrives_in_days": 26}])
    assert short(r) == {
        "O-1043": (10, 14, 26, 12),
        "O-1044": (30, 18, 26, 8),
        "O-1045": (50, 21, 26, 5),
    }


def test_email_02_kendall_options():
    option1 = data.check_coverage("TR-29", [{"qty": 160, "arrives_in_days": 8},
                                            {"qty": 240, "arrives_in_days": 22}])
    option2 = data.check_coverage("TR-29", [{"qty": 400, "arrives_in_days": 12}])
    assert short(option1) == {}
    assert short(option2) == {"O-1046": (40, 9, 12, 3)}


def test_email_03_keystone_on_schedule():
    assert short(data.check_coverage("BP-48", [{"qty": 150, "arrives_in_days": 6}])) == {}


def test_short_order_holds_up_later_ones():
    # 70 arrive on day 5. On hand (40) covers O-1041. O-1042 (30) ships day 10 from the arrival.
    # O-1043 (100) is short; O-1044 (30, day 18) could be filled from what's left, but it
    # waits behind O-1043 until day 30 brings enough for both.
    r = data.check_coverage("MC-500", [{"qty": 70, "arrives_in_days": 5},
                                       {"qty": 500, "arrives_in_days": 30}])
    s = short(r)
    assert s["O-1043"] == (60, 14, 30, 16)
    assert s["O-1044"] == (30, 18, 30, 12)


def test_never_covered():
    s = short(data.check_coverage("MC-500", []))   # nothing more arrives; 40 on hand
    assert "O-1041" not in s
    assert s["O-1042"] == (30, 10, None, None)


def test_bad_input():
    for args in [("XX-1", []), ("MC-500", [{"qty": -1, "arrives_in_days": 1}]),
                 ("MC-500", [{"qty": "lots", "arrives_in_days": 1}]), ("MC-500", [{"qty": 1}])]:
        try:
            data.check_coverage(*args)
        except DataError:
            continue
        raise AssertionError(f"no error for {args}")


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, fn in tests:
        fn()
        print(f"ok  {name}")
    print(f"{len(tests)} tests passed")
