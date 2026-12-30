"""How well the local 4B model reads sentences for APPOLO. It needs the model, so it is not part of the automatic tests.

    .venv\\Scripts\\python -m backend.tests.eval_appolo [http://address-of-a-running-model-server]

A reading is right, refused (the checks caught it, and APPOLO falls back on the rules or asks) or WRONG (it would have been believed).
"""
import asyncio
import re
import sys
import time

from backend.appolo.readers import Readers
from backend.appolo.rules import SURE, read
from backend.appolo.schema import Refused
from backend.appolo.verify import settle
from backend.brain.model import LocalModel, ModelError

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


async def main():
    sys.stdout.reconfigure(encoding="utf-8")
    model = LocalModel(port=8791, url=next((a for a in sys.argv[1:] if a.startswith("http")), None))
    await model.start()
    readers, count, times = Readers(model=model), {"right": 0, "refused": 0, "WRONG": 0}, []
    try:
        for said, operations, categories, words, negated in SAMPLES:
            began, got = time.perf_counter(), ""
            try:
                raw = await readers._ask_local(said, [])
                got = shown(raw)
                reading = readers._trusted(raw, said)
                memories = [settle(m, said, len(reading["memories"]) == 1) for m in reading["memories"]]
                text = " ; ".join(f"{m['normalised_content']} {m['reason'] or ''} {m['temporal_context'] or ''}" for m in memories) or " ".join(reading["query"]["words"])
                ok = reading["operation_intent"] in operations.split() and (not words or bool(re.search(words, text, re.I | re.S)))
                if memories and categories:
                    ok = ok and all(m["category"] in categories.split() for m in memories)
                    ok = ok and (negated is None or any(m["negated"] for m in memories) == negated)
                verdict = "right" if ok else "WRONG"
            except (Refused, ModelError) as error:
                verdict, got = "refused", f"{error} {got}"
            times.append(time.perf_counter() - began)
            count[verdict] += 1
            print(f"{verdict:8}{times[-1]:5.1f}s {'(rules are sure) ' if read(said, False)['confidence'] >= SURE else ''}{said}" + ("" if verdict == "right" else f"\n         got: {got}"), flush=True)
        print(f"\n{count}. First reading {times[0]:.1f}s, after that middle {sorted(times[1:])[len(times) // 2]:.1f}s, slowest {max(times[1:]):.1f}s.")
    finally:
        await model.close()


def shown(reading: dict) -> str:
    kept = [f"{m['category']}: {m['normalised_content']}{' (not)' if m['negated'] else ''} | {m['reason']} | {m['temporal_context']}" for m in reading["memories"]]
    return f"{reading['operation_intent']} {kept or reading['query']['words']}"


if __name__ == "__main__":
    asyncio.run(main())
