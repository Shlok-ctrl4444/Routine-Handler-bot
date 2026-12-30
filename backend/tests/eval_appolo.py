"""How well the local 4B model reads sentences for APPOLO. It needs the model, so it is not part of the automatic tests.

    .venv\\Scripts\\python -m backend.tests.eval_appolo [http://address-of-a-running-model-server]

A reading is right, unsure (APPOLO asks instead of saving) or WRONG (it would have been believed). It goes through the rules, the model and the checks, as in the app.
"""
import asyncio
import re
import sys
import time
from datetime import datetime

from backend.appolo.readers import Readers
from backend.appolo.verify import settle
from backend.brain.model import LocalModel

# The message, what it asks for, the categories that fit, words that must be kept, and whether it says "not".
SAMPLES = [
    ("Honestly mornings are when my brain works best, evenings not so much", "create", "preference fact habit", "morning", None),
    ("You know what, I've really gone off sushi lately", "create", "preference", "sushi", True),
    ("My sister Kavya finally got that job at Infosys in Pune", "create", "fact event", "Kavya.*Infosys", False),
    ("The thing with my old laptop is the battery dies after 40 minutes", "create", "device fact", "40", None),
    ("Gotta get the DBMS record signed before Thursday or sir will kill me", "create", "task intention", "DBMS", False),
    ("Been thinking I should pick up Rust because everyone at work uses it", "create", "goal intention", "Rust", False),
    ("Whenever I study for exams I do 50 minutes and then a 10 minute break", "create", "habit workflow", "50.*10", False),
    ("Met Professor Iyer yesterday, she's fine with me changing the project topic", "create", "event fact", "Iyer", False),
    ("Ananya can't have dairy so no paneer when she comes over", "create", "fact preference", "Ananya", True),
    ("Pretty sure my passport runs out in 2029 but I'd have to check", "create", "fact event", "2029", False),
    ("Turns out Karthik isn't moving to Bangalore after all", "create update", "fact event", "Karthik", True),
    ("My landlord bumped the rent up to 18000 from January", "create update", "fact event", "18000", False),
    ("The gym isn't at 6 any more, they moved my slot to 7", "update create", "event habit fact task", "7", None),
    ("That internship at Bosch, yeah, I didn't end up taking it", "create update", "fact event", "Bosch", True),
    ("One day I want to run a marathon, probably the Mumbai one", "create", "goal intention", "marathon", False),
    ("Dad's car is a white Swift, number ends in 4471", "create", "fact device", "4471", False),
    ("For deploying I first run the tests, then build, then push to the server", "create", "workflow habit", "test.*(build|push)", False),
    ("What was that restaurant Rohan kept going on about?", "ask", "", "restaurant|rohan", None),
    ("Did I ever mention what Ananya can't eat?", "ask", "", "ananya", None),
    ("Any idea which languages I was planning on learning?", "ask", "", "language", None),
    ("You can bin whatever I told you about the gym", "forget", "", "gym", None),
    ("The DBMS record's signed, so that's sorted", "complete update", "", "dbms|record", None),
    ("Haha fair enough, you're quick today", "chat", "", "", None),
    ("Wow it's hot outside", "chat create", "", "", None),
]


# Written after the instructions were changed, and not used to change them.
FRESH = [
    ("My brother Nikhil has moved into a flat near Hebbal lake", "create", "fact event", "Nikhil.*Hebbal", False),
    ("Can't deal with loud restaurants, never could", "create", "preference fact", "loud restaurants", True),
    ("The projector in lab 3 only works if you plug in HDMI first", "create", "knowledge fact workflow device", "3.*HDMI", None),
    ("Before I forget, the plumber said he'd come round on Saturday at 11", "create", "event fact task", "plumber", False),
    ("Ended up scoring 82 in the networks midterm", "create", "event fact", "82", False),
    ("Swathi's birthday is the 9th of March, she's turning 21", "create", "fact event", "Swathi", False),
    ("I should really start reading before bed instead of scrolling", "create", "intention goal task habit", "reading", None),
    ("Rent's due on the 5th and it comes out of my HDFC account", "create", "fact task event habit", "HDFC|rent", False),
    ("We're not doing the Hampi trip in January any more, it's February now", "update create", "event fact intention", "Feb", None),
    ("My monitor's a 27 inch Dell, bought it used for 9000", "create", "device fact event", "27.*Dell", False),
    ("Doctor told me to cut down on salt", "create", "task fact event goal intention", "salt", None),
    ("I reckon Vim is overrated", "create", "opinion", "Vim", None),
    ("Pretty much every Sunday I call my grandmother", "create", "habit", "grandmother", False),
    ("Aditi lent me her calculator, need to give it back by Tuesday", "create", "task event fact", "calculator", False),
    ("Not a fan of group projects if I'm honest", "create", "preference opinion", "group projects", True),
    ("Remind me, who was it that had my charger?", "ask", "", "charger", None),
    ("Was it the 82 or the 85 I got in networks?", "ask", "", "networks|82|85", None),
    ("Scrap what I said about reading before bed", "forget", "", "reading|bed", None),
    ("Gave Aditi her calculator back", "complete update create", "event fact", "calculator", False),
    ("Ugh, I'm so sleepy right now", "chat create", "", "", None),
]


async def main():
    sys.stdout.reconfigure(encoding="utf-8")
    model = LocalModel(port=8791, url=next((a for a in sys.argv[1:] if a.startswith("http")), None))
    await model.start()
    readers, seen = Readers(model=model), []
    ask_local = readers._ask_local

    async def watched(message, before):
        seen.append(await ask_local(message, before))
        return seen[-1]
    readers._ask_local = watched
    try:
        for title, samples in (("Known sentences", SAMPLES), ("New sentences", FRESH)):
            print(f"\n{title}")
            count, times = {"right": 0, "unsure": 0, "WRONG": 0}, []
            for said, operations, categories, words, negated in samples:
                seen.clear()
                began = time.perf_counter()
                reading, who = await readers.read(said, datetime(2026, 12, 30, 17), [], [], False)
                took = time.perf_counter() - began
                if seen:
                    times.append(took)
                memories = [settle(m, said, len(reading["memories"]) == 1, who == "rules") for m in reading["memories"]]
                text = " ; ".join(f"{m['normalised_content']} {m['reason'] or ''} {m['temporal_context'] or ''}" for m in memories) or " ".join(reading["query"]["words"])
                ok = reading["operation_intent"] in operations.split() and (not words or bool(re.search(words, text, re.I | re.S)))
                if memories and categories:
                    ok = ok and all(m["category"] in categories.split() for m in memories)
                    ok = ok and (negated is None or any(m["negated"] for m in memories) == negated)
                verdict = "unsure" if reading["confidence"] < 0.6 else "right" if ok else "WRONG"
                count[verdict] += 1
                refused = f"\n         refused: {shown(seen[-1])}" if seen and who == "rules" else ""
                print(f"{verdict:7}{who:6}{took:5.1f}s {said}\n         {shown(reading)}{refused}", flush=True)
            times.sort()
            print(f"{count}." + (f" The model read {len(times)}: middle {times[len(times) // 2]:.1f}s, slowest {times[-1]:.1f}s." if times else ""))
    finally:
        await model.close()


def shown(reading: dict) -> str:
    kept = [f"{m['category']}: {m['normalised_content']}{' (not)' if m['negated'] else ''} | {m['reason']} | {m['temporal_context']}" for m in reading["memories"]]
    return f"{reading['operation_intent']} {kept or reading['query']['words']}"


if __name__ == "__main__":
    asyncio.run(main())
