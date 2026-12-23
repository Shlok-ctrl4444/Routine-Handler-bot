"""Opening apps and other phone actions, with a stand-in for Android."""
import asyncio
import json
from datetime import datetime

import pytest

from backend.skills.device import CONTACTS, FAILED, LOCKED, Device, parse, without_people
from backend.tests import eval_routine as samples
from backend.tests.test_phone import Host, ask, host, phone  # noqa: F401
from backend.tests.unseen_phone import UNSEEN

NOW = datetime(2026, 12, 22, 15, 20)  # a Tuesday
PEOPLE = [("Mummy", "98765 00001"), ("Mummy", "020 1234"), ("Rahul Sharma", "98765 00002"), ("Rahul Verma", "98765 00003"), ("Priya", "98765 00004")]


def do(host, text, saved=()):
    host.acts.clear()
    answer = asyncio.run(Device(host).answer(text, NOW, saved))
    return answer, host.acts[0] if host.acts else None


@pytest.mark.parametrize("said, app", [
    ("open WhatsApp", "WhatsApp"), ("Open what's app.", "WhatsApp"), ("Hey Kronos, can you open the youtube app please?", "YouTube"), ("open you tube music", "YouTube Music"),
    ("launch insta", "Instagram"), ("open instagran", "Instagram"), ("open twitter", "X"), ("start whatsapp", "WhatsApp"), ("open the play store", "Play Store")])
def test_opens_apps(host, said, app):
    assert do(host, said) == (f"Opening {app}.", {"do": "open", "id": f"{app}/x"})


def test_apps_that_are_not_there(host):
    assert do(host, "open Netflix") == ("I can't find an app called Netflix on this phone.", None)
    assert do(host, "start gym") == do(host, "run 5k tomorrow") == do(host, "open my routine") == (None, None)
    assert do(host, "start clock", ["Clock"]) == (None, None)
    assert "swipe Instagram away" in do(host, "close instagram")[0]


def test_alarms_and_timers(host):
    assert do(host, "wake me up at 6:30") == ("Alarm set for 6:30 AM tomorrow.", {"do": "alarm", "hour": 6, "minute": 30, "days": "", "label": ""})
    assert do(host, "set an alarm for 6")[0] == "Alarm set for 6 PM today."
    assert do(host, "wake me up at 7 every weekday")[1]["days"] == "01234"
    assert do(host, "set a timer for five minutes") == ("Timer set for 5 minutes.", {"do": "timer", "seconds": 300, "label": ""})
    assert do(host, "timer for 1 hour and 30 minutes")[1] == {"do": "timer", "seconds": 5400, "label": ""}
    assert do(host, "set a timer called eggs for 3 minutes")[1]["label"] == "eggs"
    assert "What time" in do(host, "set an alarm")[0] and "How long" in do(host, "set a timer")[0]
    # Android's clock can't do these, or a reminder is better
    assert do(host, "wake me on friday at 6") == do(host, "set an alarm for 5 pm to take out the trash") == (None, None)


def test_a_call_waits_for_the_user(host):
    assert do(host, "call mom") == (CONTACTS, None)
    host.people = PEOPLE
    assert do(host, "call mom")[1] == {"do": "dial", "number": "98765 00001"}
    assert do(host, "Call Rahul Verma.")[1]["number"] == "98765 00003"
    answer, act = do(host, "call rahul")
    assert "Rahul Sharma and Rahul Verma" in answer and act is None
    assert do(host, "call 98765 43210")[1]["number"] == "9876543210"
    assert do(host, "call Zubin") == ("I can't find Zubin in your contacts.", None)
    assert do(host, "call mom at 7") == do(host, "call me Sam") == do(host, "text mom at 7") == (None, None)


def test_a_message_waits_for_the_user(host):
    host.people = PEOPLE
    assert do(host, "text mom I'm late")[1] == {"do": "sms", "number": "98765 00001", "text": "I'm late"}
    assert do(host, "send a whatsapp message to priya saying I'll be there at 7")[1] == {"do": "whatsapp", "number": "98765 00004", "text": "I'll be there at 7"}
    assert do(host, "message rahul sharma on whatsapp")[1] == {"do": "whatsapp", "number": "98765 00002", "text": ""}


@pytest.mark.parametrize("said, act", [
    ("turn on the torch", {"do": "torch", "on": True}), ("flashlight off", {"do": "torch", "on": False}), ("volume up", {"do": "volume", "by": 1}),
    ("set the volume to 50%", {"do": "volume", "to": 50}), ("pause the music", {"do": "media", "key": "pause"}), ("next song", {"do": "media", "key": "next"}),
    ("turn off wifi", {"do": "settings", "page": "wifi"}), ("play some arijit singh songs", {"do": "play", "what": "arijit singh songs"}),
    ("play lofi on youtube", {"do": "view", "uri": "https://www.youtube.com/results?search_query=lofi"}),
    ("open youtube and search for tom & jerry", {"do": "view", "uri": "https://www.youtube.com/results?search_query=tom%20%26%20jerry"}),
    ("navigate to Pune station", {"do": "view", "uri": "https://www.google.com/maps/dir/?api=1&destination=Pune%20station"}),
    ("take a selfie", {"do": "camera", "video": False, "selfie": True})])
def test_other_actions(host, said, act):
    assert do(host, said)[1] == act


def test_a_locked_phone_gives_nothing_away(host):
    host.people, host.lock = PEOPLE, True
    for said in ("open whatsapp", "call mom", "call rahul", "text priya hello", "set an alarm for 6"):
        assert do(host, said) == (LOCKED, None)
    assert do(host, "turn on the torch")[1]


def test_says_when_the_phone_refuses(host):
    host.works = False
    assert do(host, "open whatsapp")[0] == do(host, "turn on the torch")[0] == FAILED


def test_leaves_routine_and_chat_messages_alone():
    asked = [m for questions in [*UNSEEN.values(), *(q for _, q in [*samples.QUESTIONS.values(), *samples.FRESH.values()])] for m, *_ in questions]
    taken = {m for m in asked if (wish := parse(m, NOW)) and wish["do"] != "alarm"}
    assert len(asked) > 130 and not taken


def test_names_and_texts_stay_out_of_the_cloud():
    talk = [("user", "hi"), ("assistant", "Hello!"), ("user", "text mom I'm late"), ("assistant", "Here's your text message to Mummy. Check it and tap send."), ("user", "tell me a joke")]
    history = [{"role": r, "content": c} for r, c in talk]
    assert [m["content"] for m in without_people(history)] == ["hi", "Hello!", "tell me a joke"]


def test_in_a_conversation(phone, host):
    phone.open("main")
    assert ask(phone, host, "open whatsapp", 1) == "Opening WhatsApp."
    assert ask(phone, host, "what can you open?", 2)
    assert "What should I remind you about" in ask(phone, host, "remind me at 7", 3)
    assert "WhatsApp" not in ask(phone, host, "call Mom", 4)  # the answer to its question
    assert [a["do"] for a in host.acts] == ["open"]
