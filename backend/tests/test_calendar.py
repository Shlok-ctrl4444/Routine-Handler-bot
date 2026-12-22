import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend.main import create_app
from backend.memory.store import Store
from backend.skills.routine import reminders
from backend.skills.routine.calendar import Calendar, CalendarError, read
from backend.tests.test_chat import PAGE, FakeModel, until
from backend.tests.test_routine import NOW, ask, skill  # noqa: F401 (skill is a fixture)
from fastapi.testclient import TestClient

INDIA = timezone(timedelta(hours=5, minutes=30))
ADDRESS = "https://calendar.google.com/calendar/ical/sam%40example.com/private-abc123/basic.ics"


def event(uid, start, end, title, *extra):
    return "\r\n".join(["BEGIN:VEVENT", f"UID:{uid}", "DTSTAMP:20261201T000000Z", f"DTSTART{start}", f"DTEND{end}",
                        f"SUMMARY:{title}", *extra, "END:VEVENT"])


def feed(*events):
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Google Inc//Google Calendar 70.9054//EN", *events, "END:VCALENDAR", ""]).encode()


# NOW is Tuesday 22 December 2026, 3:20 PM. Z times are UTC, so 11:30Z is 5 PM in India.
FEED = feed(
    event("dentist", ":20261222T113000Z", ":20261222T123000Z", "Dentist with Dr Rao"),
    event("standup", ";TZID=Asia/Kolkata:20261201T100000", ";TZID=Asia/Kolkata:20261201T101500", "Stand-up",
          "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "EXDATE;TZID=Asia/Kolkata:20261224T100000"),
    event("standup", ";TZID=Asia/Kolkata:20261223T113000", ";TZID=Asia/Kolkata:20261223T114500", "Stand-up (moved)",
          "RECURRENCE-ID;TZID=Asia/Kolkata:20261223T100000"),
    event("birthday", ";VALUE=DATE:20261223", ";VALUE=DATE:20261224", "Mum's birthday", "TRANSP:TRANSPARENT"),
    event("gone", ":20261223T080000Z", ":20261223T090000Z", "Cancelled call", "STATUS:CANCELLED"),
    event("no", ":20261223T080000Z", ":20261223T090000Z", "Declined party", "ATTENDEE;PARTSTAT=DECLINED:mailto:sam@example.com"),
    event("maybe", ":20261223T120000Z", ":20261223T130000Z", "Optional webinar", "TRANSP:TRANSPARENT"),
    event("old", ":20250101T080000Z", ":20250101T090000Z", "Long ago"))


def server(answers):
    """A stand-in for Google that gives each answer in turn, then repeats the last."""
    def handle(request):
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, content=answer) if isinstance(answer, bytes) else httpx.Response(answer)
    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def test_reading_repeats_moves_cancellations_and_all_day():
    events = read(FEED, NOW.date(), "sam@example.com", INDIA)
    assert [(e["start"], e["title"]) for e in events if e["start"] < "2026-12-26"] == [
        ("2026-12-21T10:00", "Stand-up"), ("2026-12-22T10:00", "Stand-up"), ("2026-12-22T17:00", "Dentist with Dr Rao"),
        ("2026-12-23T00:00", "Mum's birthday"), ("2026-12-23T11:30", "Stand-up (moved)"), ("2026-12-23T17:30", "Optional webinar"),
        ("2026-12-25T10:00", "Stand-up")]


@pytest.fixture
def connected(skill):  # noqa: F811
    skill.data.replace([{"activity": "Gym", "days": "0123456", "start": "19:00", "end": "20:00"}], NOW.date())
    skill.data.replace_events(read(FEED, NOW.date(), "sam@example.com", INDIA))
    skill.data.put("calendar_address", ADDRESS), skill.data.put("calendar_remind", "10")
    return skill


@pytest.mark.parametrize("message, line, answer", [
    ("what's my day", "schedule today", "Today you have Stand-up from 10 AM to 10:15 AM, Dentist with Dr Rao from 5 PM to 6 PM and gym from 7 PM to 8 PM."),
    ("plan for tomorrow", "schedule tomorrow", "All day: Mum's birthday."),
    ("what's next", "next", "Next is Dentist with Dr Rao at 5 PM, in 1 hour and 40 minutes."),
    ("what's left", "left", "Still to come today: Dentist with Dr Rao from 5 PM to 6 PM and gym"),
    ("When is the dentist?", None, "Dentist with Dr Rao is from 5 PM to 6 PM today."),
    ("Am I free at 5:30 today?", None, "No, at 5:30 PM today you have Dentist"),
    ("Am I free tomorrow at 5:45 pm?", None, "Yes, you're free at 5:45 PM tomorrow"),
    ("What meetings do I have on Friday?", None, "On Friday you have Stand-up"),
    ("Add lunch with Ana to my calendar on Friday at 1", None, "I can only read your Google Calendar"),
    ("when am I free today", "free today", "from 3:20 PM to 5 PM and from 6 PM to 7 PM")])
def test_answers_use_the_calendar(connected, message, line, answer):
    assert answer in ask(connected, message, *([line] if line else []))


def test_event_reminders_and_briefings(connected):
    def said(clock):
        now = NOW.replace(hour=int(clock[:2]), minute=int(clock[3:]))
        return [a.text for a in reminders.due(connected.data, now) if connected.data.claim(a.key, now)]
    assert said("16:49") == [] and said("16:50") == ["Dentist with Dr Rao starts at 5 PM, in 10 minutes."] and said("16:51") == []
    moved = [{**e, "key": e["key"] + "x", "start": "2026-12-22T18:00", "end": "2026-12-22T18:30"} if "Dentist" in e["title"] else e
             for e in connected.data.events()]
    connected.data.replace_events(moved)
    assert said("17:50") == ["Dentist with Dr Rao starts at 6 PM, in 10 minutes."]
    connected.data.set("morning", "08:00")
    assert "Ahead today: Stand-up at 10 AM, Dentist with Dr Rao at 6 PM and gym at 7 PM." in said("08:00")[0]


def test_connecting_updating_and_losing_the_connection(skill):  # noqa: F811
    async def go():
        calendar = Calendar(skill.data, server([404, FEED, httpx.ConnectError(f"cannot reach {ADDRESS}"), 500, feed(), b"<html>"]))
        for wrong in ("", "https://example.com/basic.ics", "https://calendar.google.com/calendar/embed?src=x", ADDRESS + "@evil.example"):
            with pytest.raises(CalendarError, match="isn't a Google Calendar"):
                await calendar.connect(wrong, NOW)
        with pytest.raises(CalendarError, match="didn't accept"):
            await calendar.connect(ADDRESS, NOW)
        assert not calendar.state(NOW)["connected"]
        await calendar.connect(f" {ADDRESS}\n", NOW)
        count = len(skill.data.events())
        assert count > 5 and calendar.state(NOW)["remind"] == "10"
        for problem in ("couldn't reach", "status 500"):  # the last known events stay
            await calendar.refresh(NOW)
            state = calendar.state(NOW)
            assert problem in state["problem"] and len(skill.data.events()) == count and "abc123" not in str(state)
        await calendar.refresh(NOW)
        assert skill.data.events() == [] and calendar.state(NOW)["problem"] == ""
        await calendar.refresh(NOW)
        assert "wasn't a calendar" in calendar.state(NOW)["problem"]
        calendar.disconnect()
        assert not calendar.state(NOW)["connected"] and skill.data.get("calendar_address") == ""
    asyncio.run(go())


def test_connecting_from_the_page_never_sends_the_address_back(tmp_path):
    app = create_app(Store(tmp_path / "a.db"), FakeModel(), calendar_http=server([FEED]))
    with TestClient(app) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "routine")["calendar"]["connected"] is False
        ws.send_json({"type": "calendar", "action": "connect", "address": "nonsense"})
        assert "Secret address in iCal format" in until(ws, "error")["text"]
        ws.send_json({"type": "calendar", "action": "connect", "address": ADDRESS})
        until(ws, "routine")
        state = until(ws, "routine")
        assert state["calendar"]["connected"] and "abc123" not in str(state)
        ws.send_json({"type": "calendar", "action": "remind", "minutes": "off"})
        assert until(ws, "routine")["calendar"]["remind"] == "off"
        ws.send_json({"type": "calendar", "action": "disconnect"})
        assert until(ws, "routine")["calendar"]["connected"] is False
