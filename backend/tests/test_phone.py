"""The phone app's engine, with a stand-in for Android."""
import asyncio
import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta

import httpx
import pytest

from backend.brain.cloud import Cloud
from backend.brain.phone import NO_CHAT, PhoneModel, mend, pick, without_name
from backend.memory.store import Store
from backend.phone import Phone
from backend.skills.routine import reminders
from backend.skills.routine.data import Routine
from backend.tests import eval_routine as samples
from backend.tests.unseen_phone import UNSEEN


class Host:
    def __init__(self):
        self.sent, self.sounds, self.alarms, self.notes, self.keys = [], [], [], [], {}
        self.acts, self.people, self.lock, self.works = [], [], False, True

    def send(self, page, text): self.sent.append((page, json.loads(text)))
    def sound(self, page, sound): self.sounds.append(sound)
    def speak(self, text, who="kronos"): return text.encode()
    def alarm(self, at): self.alarms.append(at)
    def notify(self, text): self.notes.append(text)
    def get_key(self, name): return self.keys.get(name, "")
    def put_key(self, name, key): self.keys[name] = key
    def locked(self): return self.lock
    def apps(self): return json.dumps([{"name": n, "id": f"{n}/x"} for n in ("WhatsApp", "YouTube", "YouTube Music", "Phone", "Clock", "Instagram", "X", "Play Store")])
    def contacts(self): return json.dumps([{"name": n, "number": number} for n, number in self.people]) if self.people else ""

    def act(self, wish):
        self.acts.append(json.loads(wish))
        return self.works

    def wait(self, kind, page="main", count=1):
        for _ in range(300):
            found = [m for p, m in self.sent if p == page and m["type"] == kind]
            if len(found) >= count:
                return found[-1]
            time.sleep(0.01)
        raise AssertionError(f"No {kind} in {self.sent}")


class NoCloud:
    on = shares = False


@pytest.fixture
def host(): return Host()


@pytest.fixture
def phone(tmp_path, host): return Phone(str(tmp_path), host)


def ask(phone, host, text, count):
    phone.receive("main", json.dumps({"type": "text", "text": text}))
    return host.wait("done", count=count)["message"]["content"]


def test_a_conversation_without_a_server(phone, host):
    phone.open("main")
    assert host.wait("history")["voice"]
    assert "add gym from 6 PM to 7 PM on Monday" in ask(phone, host, "add gym on monday from 6 to 7 pm", 1)
    assert ask(phone, host, "yes", 2).startswith("Saved")
    assert "Gym from 6 PM" in ask(phone, host, "when is gym?", 3)
    assert ask(phone, host, "why is the sky blue?", 4) == NO_CHAT
    host.wait("state", count=12)
    assert host.sounds


def test_reminders_do_not_need_the_app_to_be_open(phone, host):
    phone.open("main")
    answer = ask(phone, host, "remind me to stretch in 20 minutes", 1)
    assert "stretch" in answer and "open" not in answer
    host.wait("routine", count=2)
    assert 19 * 60 < host.alarms[-1] / 1000 - time.time() < 20 * 60 + 1
    phone.close("main")
    soon = datetime.now() - timedelta(minutes=1)
    phone._wait(run(lambda: phone.data.add_task("stand up", soon.date(), soon.strftime("%H:%M"), True)))
    phone.due()
    phone.due()
    assert len(host.notes) == 1 and "stand up" in host.notes[0]
    phone.open("main")
    assert "stand up" in host.wait("history", count=2)["messages"][-1]["content"]


def test_what_is_said_before_the_pop_up_has_loaded_is_not_lost(phone, host):
    phone.receive("popup", json.dumps({"type": "text", "text": "what time is it?"}))
    phone.open("popup")
    assert host.wait("done", page="popup")["message"]["content"].startswith("It's")
    assert [m["type"] for p, m in host.sent if p == "popup"][0] == "history"


def test_a_visible_page_says_the_reminder(phone, host):
    phone.open("main")
    host.wait("state")
    soon = datetime.now() - timedelta(minutes=1)
    phone._wait(run(lambda: phone.data.add_task("stand up", soon.date(), soon.strftime("%H:%M"), True)))
    phone.due()
    assert host.wait("alert")["aloud"] and not host.notes


async def run(work): return work()


def test_the_sarvam_voice_and_the_phones_own_when_it_fails(phone, host):
    key, texts, status = "sk_" + "b" * 32, [], [200]

    def sarvam(request):
        texts.append(json.loads(request.content)["text"])
        return httpx.Response(status[0], content=b"ab" * 40_000 if status[0] == 200 else b"")

    phone.sarvam.http = httpx.AsyncClient(transport=httpx.MockTransport(sarvam))
    phone.open("main", False)  # answers aren't read aloud in the app, but the voice can still be set up there
    assert host.wait("routine")["sarvam"]["connected"] is False
    phone.receive("main", json.dumps({"type": "sarvam", "action": "connect", "key": key}))
    assert host.wait("routine", count=2)["sarvam"]["on"] and host.keys == {"sarvam": key}
    phone.receive("main", json.dumps({"type": "sarvam", "action": "try"}))
    host.wait("state", count=3)
    assert b"".join(host.sounds) == b"ab" * 80_000 and len(texts) == 3
    host.sounds.clear()
    ask(phone, host, "what time is it?", 1)
    host.wait("state", count=5)
    assert not host.sounds

    phone.open("popup")
    status[0] = 402
    phone.receive("popup", json.dumps({"type": "text", "text": "what time is it?"}))
    assert host.wait("done", page="popup")
    host.wait("state", page="popup", count=4)
    assert b"".join(host.sounds).startswith(b"It's") and "credit" in host.wait("routine", page="popup")["sarvam"]["problem"]


def test_taking_over_the_laptops_data(phone, host, tmp_path):
    laptop = Store(tmp_path / "laptop" / "assistant.db")
    Routine(laptop.db).replace([samples.item("Chess", "0", "17:00", "18:00")], date(2026, 12, 1))
    from backend.memory.database import back_up
    backup = back_up(laptop.db, "2026-12-22")
    phone.open("main")
    assert phone.restore(str(backup)) == ""
    phone.open("main")
    assert host.wait("routine", count=2)["items"][0]["activity"] == "Chess"
    (tmp_path / "bad.db").write_bytes(b"not a database at all" * 100)
    assert phone.restore(str(tmp_path / "bad.db"))
    phone.open("main")
    assert host.wait("routine", count=3)["items"][0]["activity"] == "Chess"


def test_next_time():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    data, now = Routine(db), datetime(2026, 12, 22, 15, 20)  # a Tuesday
    assert reminders.next_time(data, now) is None
    data.replace([{**samples.item("Gym", "0", "19:00"), "remind": 1}], date(2026, 12, 1))
    assert reminders.next_time(data, now) == datetime(2026, 12, 28, 19)
    data.set("evening", "21:00")
    assert reminders.next_time(data, now) == datetime(2026, 12, 22, 21)
    data.add_task("call", now.date(), "15:30", True)
    assert reminders.next_time(data, now) == datetime(2026, 12, 22, 15, 30)
    assert reminders.next_time(data, now + timedelta(minutes=11)) == now + timedelta(minutes=11)


async def score(sets) -> tuple[int, int]:
    right = count = 0
    for items, questions in sets:
        skill = samples.new_skill(None, items)
        skill.model = PhoneModel(skill.data, NoCloud())
        skill.model.skill = skill
        previous, history = "", []
        for message, wanted in questions:
            answer = await skill.answer(message, previous, samples.NOW, list(history))
            text = answer.text if answer else None
            chat = wanted is None or (sets is CHATS and not wanted.startswith("= "))
            right += text is None if chat else bool(text and re.search(wanted.removeprefix("= "), text, re.I))
            count += 1
            previous = text or "I'm happy to talk about that."
            history += [{"role": "user", "content": message}, {"role": "assistant", "content": previous}]
    return right, count


CHATS = list(samples.CHAT.values())


def test_the_rules_understand_the_sample_messages():
    right, count = asyncio.run(score([*samples.QUESTIONS.values(), *samples.FRESH.values(), *samples.CONTEXT.values()]))
    assert right >= count - 3
    right, count = asyncio.run(score(CHATS))
    assert right == count
    right, count = asyncio.run(score([(samples.STUDENT, q) for q in UNSEEN.values()]))
    assert right >= count - 1


def test_the_cloud_picks_only_with_permission_and_only_known_actions():
    asked, answers = [], ["schedule friday", "format the disk"]

    def groq(request):
        asked.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": answers.pop(0)}}]})

    class Keys:
        def get(self): return "gsk_" + "a" * 30

    async def go():
        skill = samples.new_skill(None, samples.STUDENT)
        cloud = Cloud(skill.data, httpx.AsyncClient(transport=httpx.MockTransport(groq)), Keys())
        skill.model = PhoneModel(skill.data, cloud)
        skill.model.skill = skill
        odd = "gimme the lowdown on the last weekday"
        assert pick(odd, ["Gym"], []) is None
        cloud.turn("on", "off")
        assert await skill.answer(odd, "", samples.NOW) is None and not asked
        cloud.turn("on", "on")
        assert "Friday you have" in (await skill.answer(odd, "", samples.NOW)).text
        assert await skill.answer(odd, "", samples.NOW) is None
        assert len(asked) == 2
    asyncio.run(go())


@pytest.mark.parametrize("heard, meant", [
    ("Hey Kranos remind me to call home at 7.", "remind me to call home at 7."), ("Hey Kron is what is next", "what is next"),
    ("Hey kronos, hey kronos, hey", ""), ("nos, what's next?", "what's next?"), ("so we said hey chronus am I free at 5", "am I free at 5"),
    ("hi, change my lunch to 2", "hi, change my lunch to 2"), ("ok clean the kitchen tomorrow", "ok clean the kitchen tomorrow")])
def test_the_name_is_taken_off(heard, meant):
    assert without_name(heard) == meant


@pytest.mark.parametrize("heard, meant", [("He promised what is next.", "what is next."), ("He called us", ""), ("Holy kronos", "")])
def test_an_odd_spelling_of_the_name_is_taken_off_when_the_name_was_heard(heard, meant):
    assert without_name(heard, called=True) == meant


def test_mending_what_was_heard():
    assert mend("move Jim to sex in the evening.", ["Gym"]) == "move gym to 6 in the evening."
    assert mend("call Jim", ["Lunch"]) == "call Jim"
    assert mend("and my free tomorrow", []) == "am I free tomorrow"


def test_appolo_answers_when_he_is_called(phone, host, tmp_path):
    """The pop-up loads slowly, so his name and what was said arrive before it is ready."""
    phone.receive("popup", json.dumps({"type": "companion", "who": "appolo"}))
    phone.receive("popup", json.dumps({"type": "text", "text": "remember that I parked on level 3"}))
    phone.open("popup")
    answer = host.wait("done", page="popup")
    assert answer["who"] == "appolo" and "level 3" in answer["message"]["content"]
    phone.receive("popup", json.dumps({"type": "text", "text": "where did I park?"}))
    assert "level 3" in host.wait("done", page="popup", count=2)["message"]["content"]
    assert (tmp_path / "appolo.db").exists()
    phone.receive("popup", json.dumps({"type": "companion", "who": "kronos"}))
    phone.receive("popup", json.dumps({"type": "text", "text": "what time is it?"}))
    assert host.wait("done", page="popup", count=3)["message"]["content"].startswith("It's")


def test_appolo_has_a_voice_of_his_own(phone, host):
    spoken = []
    host.speak = lambda text, who="kronos": spoken.append(who) or text.encode()
    phone.open("popup")
    phone.receive("popup", json.dumps({"type": "text", "text": "what time is it?"}))
    host.wait("done", page="popup")
    phone.receive("popup", json.dumps({"type": "companion", "who": "appolo"}))
    phone.receive("popup", json.dumps({"type": "text", "text": "remember that I parked on level 3"}))
    host.wait("done", page="popup", count=2)
    for _ in range(100):
        if len(set(spoken)) > 1: break
        time.sleep(0.02)
    assert spoken[0] == "kronos" and spoken[-1].startswith("appolo")


def test_the_laptops_data_leaves_appolos_memories_alone(phone, host, tmp_path):
    from backend.memory.database import back_up
    backup = back_up(Store(tmp_path / "laptop" / "assistant.db").db, "2026-12-22")
    phone.open("main")
    phone.receive("main", json.dumps({"type": "companion", "who": "appolo"}))
    phone.receive("main", json.dumps({"type": "text", "text": "remember that my locker number is 214"}))
    host.wait("done")
    assert phone.restore(str(backup)) == ""
    phone.open("main")
    phone.receive("main", json.dumps({"type": "companion", "who": "appolo"}))
    phone.receive("main", json.dumps({"type": "text", "text": "what is my locker number?"}))
    assert "214" in host.wait("done", count=2)["message"]["content"]


@pytest.mark.parametrize("heard, meant", [
    ("Hey Apollo, what are my plans for today?", "what are my plans for today?"), ("Hey, up below.", ""), ("Hey yup, hello, what are my plans?", "what are my plans?"),
    ("Hey, apple ole. Remember that I hate coriander.", "Remember that I hate coriander."), ("Tay up a low", ""), ("Hey, Appolo, forget it", "forget it"),
    ("Hey Appolo, my sister is called Apple", "my sister is called Apple"), ("Hey Appolo, I follow a low carb diet", "I follow a low carb diet"), ("yes", "yes")])
def test_appolos_name_is_taken_off(phone, heard, meant):
    assert phone.understood(heard, "appolo") == meant
