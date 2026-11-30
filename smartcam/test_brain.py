from brain import after_wake_word, clean_for_speech


def test_question_after_wake_word():
    assert after_wake_word("Jarvis, what time is it?") == "what time is it"
    assert after_wake_word("hey Jarvis tell me a joke") == "tell me a joke"
    assert after_wake_word("Jarvis.") == ""
    assert after_wake_word("what's up") == "what's up"


def test_clean_for_speech_strips_markup_and_caps_length():
    assert clean_for_speech("**Hello** sir, `ok`") == "Hello sir, ok"
    long = "This is a sentence. " * 40
    out = clean_for_speech(long)
    assert len(out) <= 300 and out.endswith(".")
