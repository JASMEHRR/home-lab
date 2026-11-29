"""Decides which light scene to show from what the camera sees. No camera or network here, so it is easy to test."""

GESTURE_SCENES = {
    "Open_Palm": "focus",
    "Closed_Fist": "off",
    "Thumb_Up": "warm",
    "Thumb_Down": "dim",
    "Victory": "party",
    "Pointing_Up": "chill",
}

HOLD_SECONDS = 0.6        # a gesture must be held this long, so passing hands do not trigger it
COOLDOWN_SECONDS = 2.0    # after a gesture fires, ignore gestures for this long
AWAY_SECONDS = 60.0       # someone known must be gone this long before "walking in" counts again


class Rules:
    def __init__(self):
        self.gesture = None
        self.gesture_since = 0.0
        self.last_fire = -1e9
        self.last_seen = {}          # name -> time last seen

    def update(self, now, people, gesture):
        """people: names of known faces in view. gesture: MediaPipe gesture name or None.
        Returns (scene or None, reason)."""
        for name in people:
            was = self.last_seen.get(name)
            self.last_seen[name] = now
            if was is None or now - was > AWAY_SECONDS:
                self.last_fire = now
                return "welcome", f"{name} walked in"

        if gesture not in GESTURE_SCENES:
            self.gesture = None
            return None, ""
        if gesture != self.gesture:
            self.gesture, self.gesture_since = gesture, now
            return None, ""
        if now - self.gesture_since >= HOLD_SECONDS and now - self.last_fire >= COOLDOWN_SECONDS:
            self.last_fire = now
            self.gesture_since = now + 1e9        # needs a fresh gesture to fire again
            return GESTURE_SCENES[gesture], gesture.replace("_", " ").lower()
        return None, ""
