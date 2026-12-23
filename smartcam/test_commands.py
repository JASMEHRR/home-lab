import pytest

from commands import parse


def act(text):
    c = parse(text)
    return (c.action, c.arg) if c else None


def test_on_off():
    assert act("turn off the lights") == ("off", None)
    assert act("Turn the lights off.") == ("off", None)
    assert act("lights out") == ("off", None)
    assert act("switch on the lights") == ("on", None)
    assert act("lights on please") == ("on", None)


def test_modes_and_colours():
    assert act("ocean mode") == ("mode", "ocean")
    assert act("set the lights to aurora") == ("mode", "aurora")
    assert act("party mode") == ("mode", "party")
    assert act("night light") == ("mode", "night")
    assert act("make the lights blue") == ("colour", "blue")
    assert act("change the colour to teal") == ("colour", "teal")
    assert act("lights warm white") == ("colour", "warm white")


def test_brightness():
    assert act("set brightness to 40%") == ("brightness", 40)
    assert act("lights at 70 percent") == ("brightness", 70)
    assert act("full brightness") == ("brightness", 100)
    assert act("make it brighter") == ("brighter", 25)
    assert act("dim the lights") == ("dimmer", 25)


def test_music_and_time():
    assert act("music mode") == ("music_on", None)
    assert act("stop music mode") == ("music_off", None)
    assert act("what time is it") == ("time", None)


def test_questions_go_to_the_model():
    assert parse("give me a study tip") is None
    assert parse("how does my day look") is None
    assert parse("tell me about the ocean") is None


def test_back_and_leaving():
    assert act("I am back, it is still connected to music mode.") == ("welcome", None)
    assert act("I'm back") == ("welcome", None)
    assert act("I'm going to a different room") == ("off", None)
    assert act("good night") == ("off", None)
    assert act("why is it still on music mode") is None


def test_builtin_effects():
    assert act("ocean mode") == ("mode", "ocean")
    assert act("oceanic mode") == ("mode", "oceanic")
    assert act("lights sunset") == ("mode", "sunset")
    assert act("rainbow mode") == ("mode", "rainbow")


def test_laptop_controls():
    assert act("pause the music") == ("media", "pause")
    assert act("pause spotify") == ("media", "pause")
    assert act("play spotify") == ("media", "play spotify")
    assert act("skip this track") == ("media", "next")
    assert act("next song") == ("media", "next")
    assert act("previous song") == ("media", "previous")
    assert act("volume up") == ("volume", "up")
    assert act("mute") == ("sound", "mute")
    assert act("play lo-fi beats on youtube") == ("youtube", "lo-fi beats")
    assert act("open gmail") == ("open", "gmail")
    assert act("search for weather in patiala") == ("search", "weather in patiala")
    assert act("lights red") == ("colour", "red")
    assert parse("what's next week like") is None


def test_looking():
    assert act("what am I holding") == ("look", "close")
    assert act("who is in the room") == ("look", "room")
    assert act("what do you see") == ("look", "both")
    assert act("how do I look") == ("look", "close")


def test_default_and_long_talk():
    assert act("make purple the default colour") == ("default", ("purple", 100))
    assert act("default lights blue at 60") == ("default", ("blue", 60))
    assert parse("and also add an icon to it that is the orb and also add the same icon to ascend while you are at it please") is None
    assert act("now it turned on music mode for no reason") is None


def test_cctv():
    assert act("I'm going out, watch the room") == ("guard_on", None)
    assert act("CCTV mode") == ("guard_on", None)
    assert act("stop watching") == ("guard_off", None)


def test_teaching():
    assert act("learn my face") == ("learn_face", "me")
    assert act("Jarvis, learn this face, his name is Rahul") == ("learn_face", "Rahul")
    assert act("remember a new face as Priya") == ("learn_face", "Priya")
    assert act("meet Arjun") == ("learn_face", "Arjun")
    assert act("forget Rahul's face") == ("forget_face", "Rahul")
    assert act("who do you know") == ("list_faces", None)
    assert act("remember this as my water bottle") == ("learn_object", "water bottle")
    assert act("remember this object, it's my keys") == ("learn_object", "keys")
    assert act("forget the keys object") == ("forget_object", "keys")


def test_the_way_people_really_say_it():
    assert act("It's too dark in here") == ("brighter", 25)
    assert act("Jarvis, it's too bright in here") == ("dimmer", 25)
    assert act("I can't hear it") == ("volume", "up")
    assert act("this song is trash") == ("media", "next")
    assert act("put on some lofi") == ("youtube", "lofi")
    assert act("put on the lights") is None                 # not YouTube: left to the model
    assert act("I can't hear you") is None


@pytest.mark.parametrize("said, wanted", [
    ("Jarvis, open YouTube, and play the Rick roll.", ("youtube", "the Rick roll")),
    ("open youtube then search for lofi beats", ("youtube_search", "lofi beats")),
    ("Jarvis, search for Mr. Who's the Boss on YouTube?", ("youtube_search", "Mr. Who's the Boss")),
    ("Jarvis in YouTube search for Mr Who's the Boss?", ("youtube_search", "Mr Who's the Boss")),
    ("search for Mr. Who's the Boss", ("search", "Mr. Who's the Boss")),
    ("Jarvis C C T V.", ("guard_on", None)),
    ("go to google and look up flights to Goa", ("search", "flights to Goa")),
    ("play Never Gonna Give You Up", ("youtube", "Never Gonna Give You Up")),
    ("open youtube", ("open", "youtube")),
    ("play the music", ("media", "play")),
    ("play it", ("media", "play")),
])
def test_open_and_play_is_one_job(said, wanted):
    assert act(said) == wanted


def test_a_sum_is_not_a_brightness():
    assert act("what is 18 percent of 2500") is None
    assert act("how much is 5% of 300") is None
    assert act("I got 80 percent marks") is None
    assert act("50 percent") == ("brightness", 50)
    assert act("make it 30%") == ("brightness", 30)
    assert act("set the lights to 70 percent") == ("brightness", 70)


@pytest.mark.parametrize("said, wanted", [
    ("Jarvis, open Spotify and play Shape of You.", ("spotify", "Shape of You")),
    ("play Blinding Lights on Spotify", ("spotify", "Blinding Lights")),
    ("open spotify", ("open", "spotify")),
    ("open spotify and play something", None),
    ("play Purple Rain", ("youtube", "Purple Rain")),
    ("Jarvis Recroll.", ("youtube", "rick roll")),
    ("play the rick roll", ("youtube", "rick roll")),
    ("on Chrome click restore pages", ("click", ("restore pages", "chrome"))),
    ("Jarvis. Click rest over pages.", ("click", ("restore pages", ""))),
    ("Jarvis restored pages.", ("click", ("restore pages", ""))),
    ("press enter", None),
    ("open Spotify in Chrome", ("open", "spotify in chrome")),
    ("volume 50", ("sound", 50)),
    ("remind me in half an hour to call mum", ("timer", (1800, "call mum"))),
    ("set a timer for 90 seconds", ("timer", (90, ""))),
    ("shut down the laptop", ("refuse", None)),
    ("close the lights", None),
    ("shut up", ("nothing", None)),
    ("Thank you, Jarvis.", ("nothing", None)),
    ("Jarvis open Spotify in Chrome and play Shape of You.", ("spotify", "Shape of You")),
    ("play some music", ("media", "play spotify")),
    ("close the tab", ("tab", "close")),
    ("go to sleep", None),
    ("switch to chrome", ("switch", "chrome")),
    ("Jarvis close uh Microsoft Edge.", ("close", "microsoft edge")),
    ("close the browser", ("close", "browser")),
    ("turn on the lights", ("on", None)),
])
def test_songs_and_closing(said, wanted):
    if wanted is None:
        assert (act(said) or ("",))[0] not in ("spotify", "close", "youtube", "click", "switch")
    else:
        assert act(said) == wanted
