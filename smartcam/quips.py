"""
Jarvis's personality for fixed lines: sarcastic, slangy, a bit of roast, never mean.
line(action) picks a random one so he doesn't sound like a vending machine.
"""
import random
import string

QUIPS = {
    "off": ["Lights off. Darkness, my old friend.", "Lights out, bro. Very main-character of you.",
            "Done. Hope you know where the bed is.", "Lights off. Spooky season, no cap."],
    "on": ["Lights on. Let there be vibes.", "And we're back. Lowkey brighter already.",
           "Lights on. Try not to look directly at your life choices."],
    "colour": ["{arg}. Bold choice, I respect it.", "{arg} it is. Very aesthetic, bro.", "Going {arg}. Interior designer era."],
    "mode": ["{arg} mode. Vibes loading.", "{arg} mode on. Lowkey a whole mood.", "{arg} mode. You're welcome."],
    "brightness": ["Brightness {arg} percent. Precision, bro.", "{arg} percent. Not too much, not too little."],
    "brighter": ["Brighter. Ascending.", "Turned it up. Eyes, good luck."],
    "dimmer": ["Dimmed. Mood lighting unlocked.", "Dimmer. Very cinematic of you."],
    "music_on": ["Music mode on. Drop the beat, bro.", "Music mode. Let's see if your playlist slaps."],
    "music_off": ["Music mode off. Silence is also a vibe.", "Party's over, folks."],
    "media_pause": ["Paused. Touch grass for a sec.", "Paused. The plot can wait."],
    "media_play": ["Playing. Back to the grind.", "Resumed. Where were we."],
    "media_next": ["Skipped. That one was mid anyway.", "Next. No regrets."],
    "media_previous": ["Going back. Nostalgia hit different.", "Rewinding. Again, bro?"],
    "volume_up": ["Louder. Your neighbours love you.", "Volume up. Main character energy."],
    "volume_down": ["Quieter. Peace restored.", "Turned it down. Respectfully."],
    "volume_mute": ["Muted. Blessed silence.", "Mute. Ahh, finally."],
    "open": ["Opening {arg}. Don't get lost in there.", "{arg}, coming right up."],
    # Without the searched words: these lines are recorded, so he answers at once and never stumbles over a name.
    "search": ["Googling it. Big brain moment.", "Searching. Let's see what the internet says."],
    "youtube": ["Coming up on YouTube. Rabbit hole incoming.", "Playing it. Hope it slaps."],
    "youtube_search": ["Here's what YouTube has. Choose wisely.", "Searching YouTube. Rabbit hole incoming."],
    "default": ["{arg} is the new default. Your taste, my rules.", "Saved {arg} as default. Noted, chief."],
    "leaving": ["Lights off. Go, live your life.", "Lights off. See you, bro. Don't do anything I wouldn't."],
}

GREETINGS = ["Welcome back, sir. Lights are on, vibes restored.", "Look who's back. Lights are on, bro.",
             "Ayy, welcome back. Lights on, let's go."]
GREETINGS_NO_LIGHTS = ["Welcome back, sir.", "Ayy, you're back.", "Welcome back. I can't reach the lights though, rip."]
GREETINGS_ALREADY = ["Welcome back. Lights were already on, I'm not that dramatic.",
                     "Ayy, welcome back, bro.", "Look who decided to return. Welcome back."]


def line(action, arg=None, fallback=""):
    options = QUIPS.get(action)
    if not options:
        return fallback
    text = random.choice(options)
    return text.replace("{arg}", string.capwords(arg) if isinstance(arg, str) else str(arg)) if arg is not None else text.replace("{arg} ", "")
