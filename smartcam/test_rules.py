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


def test_off_when_everyone_leaves_once():
    r = Rules()
    assert r.update(0, ["JasMehr"], None)[0] == "welcome"
    assert r.update(30, [], None, False)[0] is None
    assert r.update(46, [], None, False) == ("off", "everyone left")
    assert r.update(100, [], None, False)[0] is None              # only once
    assert r.update(200, ["JasMehr"], None)[0] == "welcome"


def test_unknown_face_keeps_room_occupied():
    r = Rules()
    r.update(0, ["JasMehr"], None)
    assert r.update(50, [], None, True)[0] is None
    assert r.update(80, [], None, False)[0] is None


def test_quick_return_after_off_still_welcomes():
    r = Rules()
    r.update(0, ["JasMehr"], None)
    assert r.update(46, [], None, False)[0] == "off"
    assert r.update(50, ["JasMehr"], None)[0] == "welcome"
