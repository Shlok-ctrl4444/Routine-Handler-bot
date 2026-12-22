"""Asks the real model 30 typed questions about two sample routines and checks the answers.

    .venv\\Scripts\\python -m backend.tests.eval_routine [--fresh] [model server address]
Starts its own model server unless given an address. The clock is fixed at Tuesday 22 December 2026, 3:20 PM.
"""
import asyncio
import re
import sqlite3
import sys
import time
from datetime import date, datetime

from backend.brain.model import LocalModel
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill

NOW = datetime(2026, 12, 22, 15, 20)


def item(activity, days, start, end=None):
    return {"id": None, "activity": activity, "days": days, "start": start, "end": end}


STUDENT = [item("Wake up", "0123456", "07:00"), item("College", "01234", "09:00", "13:00"), item("Lunch", "0123456", "13:30"),
           item("Study", "0123456", "16:00", "18:30"), item("Gym", "024", "19:00", "20:00"), item("Sleep", "0123456", "23:00", "07:00")]
NURSE = [item("Night shift", "014", "21:00", "06:00"), item("Breakfast", "0123456", "08:00"), item("School run", "01234", "15:00", "15:45"),
         item("Piano practice", "13", "17:30", "18:15"), item("Dinner", "0123456", "19:00"), item("Yoga", "56", "10:00", "11:00")]

# (message, pattern the answer must match, or None for ordinary conversation)
QUESTIONS = {"student": (STUDENT, [
    ("What's my day look like?", r"Today you have wake up at 7 AM.*college.*lunch.*study from 4 PM.*sleep"),
    ("what's next?", r"Next is study at 4 PM, in 40 minutes"),
    ("When do I go to the gym?", r"Gym from 7 PM to 8 PM on Monday, Wednesday and Friday"),
    ("Am I free tomorrow at 7:30 in the evening?", r"No, at 7:30 PM tomorrow you have gym"),
    ("how long do I study for", r"Study .*2 hours and 30 minutes"),
    ("What do I have on Saturday?", r"On Saturday you have wake up(?!.*college).*study"),
    ("Remind me to call home at 7", r"Saved: call home at 7 PM today"),
    ("I have to submit the physics report by Friday", r"tasks: .*physics report.* on Friday"),
    ("what tasks do I have?", r"2 open: .*call home.*physics report"),
    ("I finished college for today", r"marked college done"),
    ("Remember that I don't take calls before 10", r"remember that: .*calls before 10"),
    ("Move gym to 6 in the evening", r"Gym from 6 PM to 7 PM on Monday, Wednesday and Friday\. Shall I save"),
    ("yes please", r"^Saved"),
    ("How was my week?", r"last seven days you did 1 of"),
    ("Can you give me one tip to stay focused?", None)]), "nurse": (NURSE, [
    ("What am I supposed to be doing right now?", r"Right now it's school run until 3:45 PM\. Next is piano practice at 5:30 PM"),
    ("tell me my plan for tomorrow", r"^Tomorrow you have breakfast"),
    ("Which days do I have piano?", r"Piano practice .* on Tuesday and Thursday"),
    ("Do I have any free time tomorrow?", r"Tomorrow you're free from 8 AM to 3 PM and from 3:45 PM to 7 PM"),
    ("What's left for today", r"Still to come today: school run.*piano.*dinner.*night shift(?!.*breakfast)"),
    ("When does my night shift finish?", r"Night shift from 9 PM to 6 AM"),
    ("Add swimming on Sundays from 4 to 5 pm", r"Swimming from 4 PM to 5 PM on Sunday\. Shall I save"),
    ("no, don't save it", r"didn't save"),
    ("Take yoga out of my routine", r"take yoga from 10 AM to 11 AM on weekends out"),
    ("ok", r"^Saved"),
    ("What time is yoga?", r"don't see yoga"),
    ("in 45 minutes remind me to take the laundry out", r"laundry.* at 4:05 PM today"),
    ("I've done my piano practice", r"marked piano practice done"),
    ("What day is it today?", r"Tuesday 22 December"),
    ("Thanks, that's all", None)])}

# Different wording, written after the instructions were tuned, to check they were not just fitted to the list above.
FRESH = {"fresh student": (STUDENT, [
    ("read me today's schedule please", r"Today you have wake up"),
    ("Is there anything after study?", r"sleep"),
    ("what time does college end", r"College from 9 AM to 1 PM"),
    ("Do I have gym on Thursday?", r"Gym .*Monday, Wednesday and Friday|On Thursday you have (?!.*gym)"),
    ("am I busy at 5 today", r"No, at 5 PM today you have study"),
    ("don't let me forget to pay the electricity bill tomorrow at 10", r"pay .*electricity bill at 10 AM tomorrow"),
    ("put print my notes on my list", r"tasks: .*print"),
    ("just got back from college, it's done", r"marked college done"),
    ("Lunch should be at 2 instead", r"Lunch at 2 PM every day\. Shall I save"),
    ("sounds good, yes", r"^Saved"),
    ("I want to start reading every night from 10 to 10:30", r"[Rr]eading.* from 10 PM to 10:30 PM"),
    ("cancel", r"didn't save"),
    ("did I do well this week?", r"last seven days"),
    ("I'm feeling tired today", None),
    ("what have I told you about myself?", r"haven't asked me|You told me")]),
    # Follow-ups that used to go wrong
    "follow-ups": (STUDENT, [
    ("whats my name?>", r"don't know your name yet"),
    ("next event in 2027", r"calendar isn't connected"),
    ("add one for tomorrow to start codefest", r"^What time is .*codefest tomorrow\?|^Added to your tasks: (start )?codefest tomorrow"),
    ("tomorrow ummm 10 am", r"^Saved: .*codefest at 10 AM tomorrow"),
    ("what's my plan for tomorrow?", r"codefest at 10 AM"),
    ("remind me to pay the rent", r"What time should I remind you to pay the rent\?"),
    ("friday", r"What time .*pay the rent on Friday\?"),
    ("6 pm", r"^Saved: pay the rent at 6 PM on Friday"),
    ("add chess to my routine", r"What time is chess\?"),
    ("5 to 6 pm", r"chess from 5 PM to 6 PM every day\. Shall I"),
    ("yes", r"^Saved"),
    ("remind me to call Ravi tomorrow", r"What time .*call Ravi tomorrow\?"),
    ("what's next?", r"study at 4 PM"),
    ("what time is it?", r"^It's 3:20 PM")]),
    # Deleting, which used to go wrong
    "deleting": (STUDENT + [item("Class", "0", "10:00", "12:00")], [
    ("remind me to wake me up at 6:40 pm", r"^Saved"), ("remind me to wake me up at 6:50 pm", r"^Saved"),
    ("Tell me my routine", r"^Your routine: wake up at 7 AM"),
    ("Yeah. Delete the 6:40 pm and 6:50 pm time.", r"^I removed .*6:40 PM today and .*6:50 PM today from your tasks\.$"),
    ("Why is still there wake me up at 6:50 pm remove that", r"I don't see wake me up at 6:50 PM"),
    ("Add a schedule in which I revise maths at 6:30 am.", r"at 6:30 AM every day\. Shall I"),
    ("Yeah. Tell me about my class activity", r"^Saved\. Class from 10 AM to 12 PM on Monday"),
    ("class?", r"^Class from 10 AM to 12 PM on Monday"),
    ("remove gym from my routine", r"take gym .* out of your routine")]),
    # Added with reminders, in phase 5
    "reminders": (STUDENT, [
    ("Remind me to take my vitamins every day at 9 pm", r"take (my )?vitamins at 9 PM every day, with a reminder\. Shall I"),
    ("yes", r"^Saved"),
    ("remind me about gym", r"I'll remind you: gym from 7 PM"),
    ("Can you remind me when it's time to study?", r"I'll remind you: study from 4 PM"),
    ("remind me to stretch in ten minutes", r"stretch at 3:30 PM today"),
    ("I did college and lunch", r"marked college and lunch done"),
    ("call me Sam", r"Nice to meet you, Sam"),
    ("remind me on friday at 6 to call grandma", r"call grandma at 6 (AM|PM) on Friday"),
    ("what reminders do I have?", r"2 open: .*stretch.*grandma")])}

SIMPLE = [item("Wake me up", "0123456", "06:30"), item("class", "0", "10:00", "12:00")]
WEEK = [item("Get up", "0123456", "07:00"), item("College", "01234", "09:00", "13:00"), item("Gym", "02", "19:00", "20:00")]
# Conversations where a message only makes sense with what came before. Run with --context.
CONTEXT = {
    "other days": (SIMPLE, [
        ("tell me about my todays routine", r"wake me up at 6:30 AM"),
        ("class is only for monday but add it for all other days too", r"class from 10 AM to 12 PM every day\. Shall I"), ("no", r"didn't save"),
        ("add tuesday also", r"class from 10 AM to 12 PM on Monday and Tuesday\. Shall I"), ("yes", r"^Saved"),
        ("make it till 1", r"class from 10 AM to 1 PM on Monday and Tuesday")]),
    "same": (SIMPLE, [
        ("what about monday", r"class from 10 AM to 12 PM"), ("add the same for other days too", r"class from 10 AM to 12 PM every day"), ("no", r"didn't save"),
        ("add lab on friday", r"What time is lab"), ("same as on monday", r"lab|class"), ("no", r"."),
        ("add reading", r"What time is reading"), ("right after class for an hour", r"reading from 12 PM to 1 PM")]),
    "waking": (SIMPLE, [
        ("dont wake me up on sundays", r"wake me up at 6:30 AM on Monday, Tuesday, Wednesday, Thursday, Friday and Saturday"), ("yes", r"^Saved"),
        ("wake me up half an hour later", r"wake me up at 7 AM"), ("yes", r"^Saved"),
        ("wake me up in 10 minutes", r"^Saved: .*3:30 PM today"), ("no wake me up at 6:40 pm", r"^Saved: .*6:40 PM today"),
        ("what are my reminders?", r"^You have 1 open"), ("why cant u alert ?", None), ("What all can you do?", r"^I keep your daily routine")]),
    "two reminders": (SIMPLE, [
        ("remind me to drink water at 6:40 pm", r"^Saved"), ("remind me to drink water at 6:50 pm", r"^Saved"),
        ("remove the drink water task at 6:40 pm", r"^I removed drink water at 6:40 PM"), ("the other one too", r"^I removed drink water at 6:50 PM")]),
    "gym": (WEEK, [
        ("when is gym?", r"^Gym from 7 PM to 8 PM"), ("shift it to 6", r"gym from 6 PM to 7 PM on Monday and Wednesday"), ("yes", r"^Saved"),
        ("only on fridays from now on", r"gym from 6 PM to 7 PM on Friday"), ("no", r"didn't save"),
        ("add swimming on saturday", r"What time is swimming"), ("same time as college", r"swimming from 9 AM to 1 PM on Saturday"), ("yes", r"^Saved"),
        ("I did my gym today", r"don't see|marked")]),
    "rent": (WEEK, [
        ("what's on friday", r"college"), ("and saturday?", r"Saturday you have get up"), ("remind me to pay rent", r"What time"),
        ("friday evening at 6", r"pay rent at 6 PM on Friday"), ("actually make that saturday", r"^Saved: pay rent at 6 PM on Saturday"),
        ("is college on saturday?", r"college from 9 AM|you have get up")]),
    # First written as unseen tests; the misses were then fixed
    "unseen 1": (WEEK, [
        ("when do I have college", r"^College from 9 AM"), ("push it back by an hour", r"college from 10 AM to 2 PM"), ("yeah go ahead", r"^Saved"),
        ("and skip wednesdays", r"college from 10 AM to 2 PM on Monday, Tuesday, Thursday and Friday"), ("yes", r"^Saved"),
        ("what does my thursday look like now", r"college from 10 AM to 2 PM"), ("cool thanks", None)]),
    "unseen 2": (SIMPLE + [item("Dinner", "0123456", "20:00", "20:45")], [
        ("i want to walk before dinner for 30 mins", r"walk from 7:30 PM to 8 PM every day"), ("ok", r"^Saved"),
        ("not on weekends though", r"walk from 7:30 PM to 8 PM on weekdays"), ("yes", r"^Saved"),
        ("when should i eat", r"dinner"), ("shift dinner to 9", r"dinner from 9 PM to 9:45 PM"), ("no leave it", r"didn't save")]),
    "unseen 3": (WEEK, [
        ("i need to email my professor", r"^Added to your tasks: email (my|your) professor"), ("remind me about that tomorrow at 9", r"^Saved: .*professor at 9 AM tomorrow"),
        ("make it 11 instead", r"professor at 11 AM tomorrow"), ("done with the professor email", r"ticked off"), ("what do i have left to do?", r".")]),
    # Written after all rules were finished, and not used to change them
    "new 1": (WEEK, [
        ("add yoga on tuesday and thursday from 6 to 7 in the evening", r"yoga from 6 PM to 7 PM on Tuesday and Thursday"), ("yes", r"^Saved"),
        ("can you make it 15 minutes earlier", r"yoga from 5:45 PM to 6:45 PM on Tuesday and Thursday"), ("sure", r"^Saved"),
        ("also do it on sunday", r"yoga from 5:45 PM to 6:45 PM on Tuesday, Thursday and Sunday"), ("yes", r"^Saved"),
        ("how long is it", r"yoga.*1 hour"), ("remove it", r"take yoga .*out of your routine")]),
    "new 2": (SIMPLE, [
        ("i have a dentist appointment on friday at 4", r"dentist.* at 4 PM on Friday"), ("oh wait its at 5", r"dentist.* at 5 PM on Friday"),
        ("what do i have that day", r"Friday.*dentist"), ("is my class on friday too?", r"class from 10 AM to 12 PM on Monday|dentist"),
        ("cancel the dentist", r"^I removed .*dentist"), ("thank you so much", None)]),
    "new 3": (WEEK, [
        ("i sleep at 11", r"sleep.* at 11 PM every day"), ("yes save it", r"^Saved"), ("on weekends i sleep at 1 am", r"1 AM on weekends"),
        ("no", r"didn't save"), ("whens my next thing", r"^Next is|Right now"), ("im so tired today", None),
        ("remind me to take medicine after dinner", r"What time|medicine")]),
    # The last unseen set: written after the misses above were fixed
    "final 1": (WEEK, [
        ("put guitar practice on saturdays at 5 for 45 minutes", r"guitar practice from 5 PM to 5:45 PM on Saturday"), ("yep", r"^Saved"),
        ("sunday as well", r"guitar practice from 5 PM to 5:45 PM on Saturday and Sunday|on weekends"), ("yes", r"^Saved"),
        ("actually push it to 7", r"guitar practice from 7 PM to 7:45 PM"), ("ok", r"^Saved"),
        ("whats my saturday like", r"Saturday.*guitar practice from 7 PM"), ("drop college on fridays", r"college from 9 AM to 1 PM on Monday, Tuesday, Wednesday and Thursday")]),
    "final 2": (SIMPLE, [
        ("i gotta submit the assignment by thursday", r"assignment.*Thursday"), ("ping me about it at 8 pm tomorrow", r"^Saved: .*assignment at 8 PM tomorrow"),
        ("what all do i have pending", r"assignment"), ("i submitted it", r"ticked off .*assignment"),
        ("is there class tomorrow", r"class from 10 AM to 12 PM on Monday|Tomorrow you have wake"), ("lol ok", None)]),
    "final 3": (SIMPLE, [
        ("change my wake up time to 7:15", r"wake me up at 7:15 AM every day"), ("yes", r"^Saved"), ("but on sunday let me sleep till 9", r"9 AM|Sunday"),
        ("no", r"didn't save|."), ("do i have anything on wednesday", r"(Tomorrow|Wednesday) you have wake me up at 7:15 AM"), ("how do i stop procrastinating", None)])}

# Everyday conversation. A word means it should be noticed and remembered, None means only chat, and "= ..." means an action.
CHAT = {
    "chat 1": (WEEK, [
        ("hey hows it going", None), ("ugh today was so long", None), ("my boss yelled at me in front of everyone", None),
        ("do you think i should quit", None), ("i have an interview at a design studio on thursday", "interview"),
        ("im kinda scared about it", None), ("move gym to 8 pm", "= gym from 8 PM"), ("yes", "= ^Saved"), ("thanks ur the best", None),
        ("im so tired of the gym honestly", None), ("tell me a fun fact about octopuses", None)]),
    "chat 2": (SIMPLE, [
        ("good morning!", None), ("guess what, i got a puppy named bruno", "bruno"), ("any tips for training him", None),
        ("i love playing guitar when im sad", "guitar"), ("whats the capital of australia", None), ("explain how rainbows form", None),
        ("remind me to feed bruno at 6 pm tomorrow", "= ^Saved: feed bruno at 6 PM tomorrow"), ("class was boring today", None),
        ("whats my plan for tomorrow", "= Tomorrow you have"), ("good night", None)]),
    "chat 3": (WEEK, [
        ("im bored", None), ("lets play a word game", None), ("my sister is getting married in march", "married|sister"),
        ("what should i wear", None), ("i cant sleep these days", None), ("why do we dream", None), ("am i free on sunday?", "= Sunday"),
        ("haha nice", None), ("i want to become a pilot one day", "pilot"), ("is that a good career", None)])}

# (description, expected rows as "days start end word")
SETUPS = [
    ("I wake at 7, study from 9 to 12, walk at 6 and sleep at 11.", ["0123456 07:00 - wake", "0123456 09:00 12:00 study", "0123456 18:00 - walk", "0123456 23:00 - sleep"]),
    ("On weekdays I get up at half past six, work from 9 to 5 and have dinner around 8 pm. On Saturdays I play football from 10 to 11:30.",
     ["01234 06:30 - get", "01234 09:00 17:00 work", "01234 20:00 - dinner", "5 10:00 11:30 football"]),
    ("7:00 breakfast\n8:30 - 14:00 school\n15:00 homework\n17:00 - 18:00 cricket on Monday and Wednesday\n22:30 bed",
     ["0123456 07:00 - breakfast", "0123456 08:30 14:00 school", "0123456 15:00 - homework", "02 17:00 18:00 cricket", "0123456 22:30 - bed"])]


def new_skill(model, items=()):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    data = Routine(db)
    data.replace(list(items), date(2026, 12, 1))
    return RoutineSkill(data, model)


async def main():
    sys.stdout.reconfigure(encoding="utf-8")
    model = LocalModel(port=8791, url=next((a for a in sys.argv[1:] if a.startswith("http")), None))
    await model.start()
    right, times = 0, []
    sets = CHAT if "--chat" in sys.argv else CONTEXT if "--context" in sys.argv else FRESH if "--fresh" in sys.argv else QUESTIONS
    try:
        only = next((a.split("=")[1] for a in sys.argv if a.startswith("--only=")), "")
        for name, (items, questions) in sets.items():
            if only not in name:
                continue
            skill, previous, history = new_skill(model, items), "", []
            for message, wanted in questions:
                began = time.perf_counter()
                answer = await skill.answer(message, previous, NOW, list(history))
                times.append(time.perf_counter() - began)
                text = answer.text if answer else None
                if sets is CHAT and wanted and not wanted.startswith("= "):
                    ok = text is None and skill.noticed and bool(re.search(wanted, skill.data.facts()[-1]["text"], re.I))
                elif wanted is None:
                    ok = text is None and not (sets is CHAT and skill.noticed)
                else:
                    ok = bool(text and re.search(wanted.removeprefix("= "), text, re.I))
                if sets is CHAT and skill.noticed:
                    text = f"(remembered: {skill.data.facts()[-1]['text']})"
                right += ok
                previous = answer.text if answer else "I'm happy to talk about that."
                history += [{"role": "user", "content": message}, {"role": "assistant", "content": previous}]
                print(f"{'ok  ' if ok else 'MISS'} {times[-1]:.1f}s [{name}] {message}" + ("" if ok else f"\n       got: {text}"))
        rows_right = rows = 0
        for description, wanted in SETUPS if sets is QUESTIONS else []:
            skill = new_skill(model)
            began = time.perf_counter()
            await skill.answer(description, "", NOW)
            got = [f"{i['days']} {i['start']} {i['end'] or '-'} {i['activity'].lower()}" for i in skill.draft or []]
            hits = sum(any(g.startswith(w.rsplit(" ", 1)[0]) and w.rsplit(" ", 1)[1] in g for g in got) for w in wanted)
            rows, rows_right = rows + max(len(wanted), len(got)), rows_right + hits
            print(f"setup {hits}/{len(wanted)} in {time.perf_counter() - began:.1f}s" + ("" if hits == len(wanted) == len(got) else f"\n       got: {got}"))
        times.sort()
        print(f"\nQuestions right: {right}/{len(times)}. Setup rows right: {rows_right}/{rows}. "
              f"Time to answer: middle {times[len(times) // 2]:.1f}s, slowest {times[-1]:.1f}s.")
    finally:
        await model.close()


if __name__ == "__main__":
    asyncio.run(main())
