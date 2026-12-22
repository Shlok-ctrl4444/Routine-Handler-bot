"""Decides which reminders and briefings are due. No timers here, so tests can replay a whole day."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from backend.skills.routine.data import Routine
from backend.skills.routine.times import join, label, say_day, say_time, say_wait

# How long after its time something is still worth saying, for example when the page was closed.
ACTIVITY_LASTS = timedelta(minutes=15)
BRIEFING_LASTS = timedelta(hours=3)
LATE = timedelta(minutes=2)


@dataclass
class Alert:
    key: str  # the same key is never announced twice
    text: str


def due(data: Routine, now: datetime) -> list[Alert]:
    """Everything whose time has come and that has not been announced yet, oldest first."""
    found: list[tuple[datetime, Alert]] = []
    for t in data.tasks():
        if t["remind"] and t["day"] and t["time"]:
            at = datetime.combine(date.fromisoformat(t["day"]), time.fromisoformat(t["time"]))
            if at <= now:  # a one-time reminder is never dropped, only late
                text = (f"You had a reminder at {say_time(at.time())} {say_day(at.date(), now.date())}: {t['text']}."
                        if now - at > LATE else f"Reminder: {t['text']}.")
                found.append((at, Alert(f"task:{t['id']}:{at.isoformat()}", text)))
    for day in (now.date() - timedelta(1), now.date()):  # yesterday too, for things just before midnight
        for i in data.on(day):
            at = datetime.combine(day, time.fromisoformat(i["start"]))
            if i["remind"] and not i["done"] and day.isoformat() >= i["since"] and timedelta(0) <= now - at <= ACTIVITY_LASTS:
                name = i["activity"][:1].lower() + i["activity"][1:]
                text = (f"{i['activity']} was planned for {say_time(i['start'])}." if now - at > LATE
                        else f"It's {say_time(i['start'])}, time for {name}.")
                found.append((at, Alert(f"item:{i['id']}:{at.isoformat()}", text)))
    before = data.get("calendar_remind")
    if before.isdigit():
        for e in data.events_starting(now - ACTIVITY_LASTS, now + timedelta(minutes=int(before))):
            start = datetime.fromisoformat(e["start"])
            if now - start <= ACTIVITY_LASTS:
                wait = round((start - now).total_seconds() / 60)
                text = (f"{e['title']} was planned for {say_time(start.time())}." if now - start > LATE
                        else f"{e['title']} starts now." if wait <= 0
                        else f"{e['title']} starts at {say_time(start.time())}, in {say_wait(wait)}.")
                found.append((start - timedelta(minutes=int(before)), Alert(f"event:{e['key']}", text)))
    settings = data.settings()
    for kind, write in (("morning", morning), ("evening", evening)):
        if settings[kind]:
            at = datetime.combine(now.date(), time.fromisoformat(settings[kind]))
            if timedelta(0) <= now - at <= BRIEFING_LASTS and not data.announced(f"{kind}:{at.isoformat()}"):
                found.append((at, Alert(f"{kind}:{at.isoformat()}", write(data, now, settings["name"]))))
    return [alert for _, alert in sorted(found, key=lambda f: f[0]) if not data.announced(alert.key)]


def next_time(data: Routine, now: datetime) -> datetime | None:
    """When something is next due, so the phone can sleep until then. It may be a little early, never late."""
    times = [datetime.combine(date.fromisoformat(t["day"]), time.fromisoformat(t["time"]))
             for t in data.tasks() if t["remind"] and t["day"] and t["time"]]
    settings = data.settings()
    for ahead in range(8):
        day = now.date() + timedelta(ahead)
        times += [datetime.combine(day, time.fromisoformat(i["start"])) for i in data.on(day) if i["remind"] and not i["done"]]
        times += [datetime.combine(day, time.fromisoformat(settings[kind])) for kind in ("morning", "evening") if settings[kind]]
    before = data.get("calendar_remind")
    if before.isdigit():
        early = timedelta(minutes=int(before))
        times += [datetime.fromisoformat(e["start"]) - early for e in data.events_starting(now, now + timedelta(8))]
    return now if due(data, now) else min((t for t in times if t > now), default=None)


def skip_past(data: Routine, now: datetime, before: set[str]):
    """After a change on the page, keeps something whose time already passed today from going off at once.
    before holds the keys that were already due, which must still be announced."""
    for alert in due(data, now):
        if alert.key not in before and not alert.key.startswith("task:"):
            data.claim(alert.key, now)


def plan(items: list[dict]) -> str:
    return join([f"{label(i)} at {say_time(i['start'])}" for i in items])


def morning(data: Routine, now: datetime, name: str) -> str:
    agenda = data.agenda(now.date())
    items = [i for i in agenda if i["start"] >= now.strftime("%H:%M")]
    all_day = [i["activity"] for i in agenda if not i["start"]]
    tasks = [t["text"] for t in data.tasks() if t["day"] is None or t["day"] <= now.date().isoformat()]
    text = f"Good morning{f', {name}' if name else ''}. It's {now:%A} {now.day} {now:%B}. "
    text += f"Ahead today: {plan(items)}." if items else "Nothing is planned ahead today."
    if all_day:
        text += f" All day: {join(all_day)}."
    if tasks:
        text += f" Open task{'s' if len(tasks) > 1 else ''}: {join(tasks)}."
    return text


def evening(data: Routine, now: datetime, name: str) -> str:
    begun = [i for i in data.on(now.date()) if i["start"] <= now.strftime("%H:%M")]
    missing = [i["activity"][:1].lower() + i["activity"][1:] for i in begun if not i["done"]]
    finished = data.finished_tasks(now.date())
    text = f"Evening check-in{f', {name}' if name else ''}. "
    if begun:
        text += f"You ticked off {len(begun) - len(missing)} of {len(begun)} {'activity' if len(begun) == 1 else 'activities'} so far today."
        text += f" Not ticked: {join(missing)}. Tell me which ones you did." if missing else " Well done."
    else:
        text += "Nothing from your routine was planned so far today."
    if finished:
        text += f" You also finished {join([t['text'] for t in finished])}."
    if tomorrow := [i for i in data.agenda(now.date() + timedelta(1)) if i["start"]]:
        text += f" Tomorrow starts with {plan(tomorrow[:1])}."
    return text
