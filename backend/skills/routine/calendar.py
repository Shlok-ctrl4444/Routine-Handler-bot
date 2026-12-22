"""Reads the user's Google Calendar through its secret iCal address. It never changes the calendar.

The address works like a password: it stays in the local database, and is never sent to the page or written to a log.
"""
import asyncio
import re
from datetime import date, datetime, time, timedelta, tzinfo
from urllib.parse import unquote

import httpx

from backend.memory.database import transaction
from backend.skills.routine.data import Routine

ADDRESS = re.compile(r"https://calendar\.google\.com/calendar/ical/([^/\s?#]+)/(?:private-[^/\s?#]+|public)/(?:basic|full)\.ics")
DAYS_AHEAD = 180
MAX_BYTES = 20_000_000


class CalendarError(Exception):
    """Its text is shown to the user."""


def read(feed: bytes, today: date, owner: str = "", zone: tzinfo | None = None) -> list[dict]:
    """Events from yesterday to DAYS_AHEAD, with repeats written out. Times are in zone, or else this computer's."""
    import icalendar
    import recurring_ical_events

    try:
        parsed = icalendar.Calendar.from_ical(feed)
        found = recurring_ical_events.of(parsed, skip_bad_series=True).between(today - timedelta(1), today + timedelta(DAYS_AHEAD))
    except ValueError as error:
        raise CalendarError("Google's answer wasn't a calendar. Check the address and connect again.") from error

    def local(moment) -> datetime:
        if not isinstance(moment, datetime):
            return datetime.combine(moment, time())
        return (moment.astimezone(zone) if moment.tzinfo else moment).replace(tzinfo=None, second=0, microsecond=0)

    events = {}
    for e in found:
        if str(e.get("STATUS", "")).upper() == "CANCELLED" or declined(e, owner):
            continue
        start = e["DTSTART"].dt
        begins, ends = local(start), local(e.end)
        key = f"{e.get('UID', '')}:{begins.isoformat()}"
        events[key] = {"key": key, "title": re.sub(r"\s+", " ", str(e.get("SUMMARY") or "")).strip()[:200] or "Busy",
                       "start": begins.isoformat(timespec="minutes"), "end": max(begins, ends).isoformat(timespec="minutes"),
                       "all_day": int(not isinstance(start, datetime)), "busy": int(str(e.get("TRANSP", "")).upper() != "TRANSPARENT")}
    return sorted(events.values(), key=lambda e: (e["start"], e["title"]))


def declined(event, owner: str) -> bool:
    people = event.get("ATTENDEE", [])
    for person in people if isinstance(people, list) else [people]:
        if owner and str(person).lower().removeprefix("mailto:") == owner.lower():
            return str(person.params.get("PARTSTAT", "")).upper() == "DECLINED"
    return False


class Calendar:
    def __init__(self, data: Routine, http: httpx.AsyncClient | None = None):
        self.data = data
        self.http = http or httpx.AsyncClient(timeout=20)
        self.problem = ""

    def state(self, now: datetime) -> dict:
        soon = (now + timedelta(7)).isoformat()
        return {"connected": bool(self.data.get("calendar_address")), "updated": self.data.get("calendar_updated"),
                "remind": self.data.get("calendar_remind"), "problem": self.problem,
                "events": [e for e in self.data.events() if e["end"] > now.date().isoformat() and e["start"] < soon]}

    async def connect(self, address: str, now: datetime):
        address = str(address).strip()
        if not ADDRESS.fullmatch(address):
            raise CalendarError("That isn't a Google Calendar iCal address. Copy the one named "
                                "\"Secret address in iCal format\", which ends in basic.ics.")
        events = await self._fetch(address, now)
        self.data.put("calendar_address", address)
        if not self.data.get("calendar_remind"):
            self.data.put("calendar_remind", "10")
        self._keep(events, now)

    def disconnect(self):
        for name in ("calendar_address", "calendar_updated", "calendar_remind"):
            self.data.put(name, "")
        self.data.replace_events([])
        self.problem = ""

    def set_reminder(self, minutes: str):
        if minutes not in ("off", "0", "10", "30"):
            raise CalendarError("Pick one of the reminder choices.")
        self.data.put("calendar_remind", minutes)

    async def refresh(self, now: datetime):
        """Keeps the last known events when Google can't be reached."""
        address = self.data.get("calendar_address")
        if not address:
            return
        try:
            events = await self._fetch(address, now)
        except CalendarError as error:
            self.problem = str(error)
            return
        if self.data.get("calendar_address") == address:  # not disconnected or changed meanwhile
            self._keep(events, now)

    def _keep(self, events: list[dict], now: datetime):
        with transaction(self.data.db):
            self.data.replace_events(events)
            self.data.put("calendar_updated", now.isoformat(timespec="minutes"))
        self.problem = ""

    async def _fetch(self, address: str, now: datetime) -> list[dict]:
        try:
            feed = b""
            async with self.http.stream("GET", address) as response:
                status = response.status_code
                async for part in response.aiter_bytes():
                    feed += part
                    if len(feed) > MAX_BYTES:
                        raise CalendarError("That calendar is too large to read.")
        except httpx.HTTPError:  # not logged or chained, because the error text can hold the address
            raise CalendarError("I couldn't reach Google Calendar. Check the internet connection.") from None
        if status in (401, 403, 404):
            raise CalendarError("Google didn't accept that address. It may have been reset, so copy it again and connect.")
        if status != 200:
            raise CalendarError(f"Google Calendar isn't answering properly right now (status {status}).")
        return await asyncio.to_thread(read, feed, now.date(), unquote(ADDRESS.fullmatch(address)[1]))

    async def close(self):
        await self.http.aclose()
