from rules import Rules


def test_walk_in_once_then_again_after_away():
    r = Rules()
    assert r.update(0, ["JasMehr"], None)[0] == "welcome"
    assert r.update(5, ["JasMehr"], None)[0] is None
    assert r.update(100, ["JasMehr"], None)[0] == "welcome"


def test_gesture_needs_hold():
    r = Rules()
    assert r.update(0, [], "Open_Palm")[0] is None
    assert r.update(0.3, [], "Open_Palm")[0] is None
    assert r.update(0.7, [], "Open_Palm")[0] == "focus"
    assert r.update(1.5, [], "Open_Palm")[0] is None          # held on, no repeat


def test_cooldown_and_unknown_gesture():
    r = Rules()
    r.update(0, [], "Closed_Fist")
    assert r.update(0.7, [], "Closed_Fist")[0] == "off"
    r.update(1.0, [], "Victory")
    assert r.update(1.7, [], "Victory")[0] is None             # inside cooldown
    assert r.update(2.8, [], "Victory")[0] == "party"
    assert r.update(3.0, [], "ILoveYou")[0] is None
