"""What the model is told when it picks an action. It only picks and copies; skill.py does the work."""

# One short line, because every word takes time. The grammar makes any other output impossible.
ACTION_GRAMMAR = r'''
root ::= "schedule " t | "left" | "next" | "when " t | "free " t | "tasks" | "task " t "| " t | "remind " t "| " t | "done " t | "remember " t | "note " t | "facts" | "summary " t | "list" | "routine" | "add " n | "change " n | "delete " n | "time" | "chat"
t ::= [^|\n]{1,90}
n ::= [^|;\n]{1,60}
'''

PICK = """You turn the user's newest message into one command for a daily routine assistant. The saved items and the conversation tell you what "it", "the same" and short replies mean. Write names as they are saved. Copy times and days as the user wrote them. Write "none" for a missing WHEN.

schedule DAY: read out the plan for a day
left: what remains today
next: what is happening now or next
when NAME: what time or day one item is, or how long it takes
free TIME OR DAY: whether they are free, or when they have free time
list: read out the whole routine
tasks: read out tasks and reminders
task TEXT | WHEN: save something to do once
remind TEXT | WHEN: they ask to be reminded or woken once
add NAME: a new repeating activity, which is not saved yet
change NAME: new days or a new time for a saved item, or skipping it on some days
delete NAME: remove a saved item completely
done NAME: they finished something
remember FACT: they ask you to remember something
note FACT: while chatting, they mention something about their life worth knowing later, such as an exam, a trip, a person, a job or something they love
facts: what is known about the user
summary PERIOD: how well they kept their habits
routine: they describe several activities of their usual day with times
time: the current time or date
chat: greetings, thanks, feelings, advice, opinions, complaints, stories, general knowledge, questions about the assistant, anything else

Examples:
What's my day look like? => schedule today
What do I have on Friday? => schedule friday
Do I have anything after lunch? => schedule today
What's still left today? => left
What should I be doing right now? => next
What time is yoga? => when yoga
How long is my work block? => when work
Am I free at 4? => free at 4
When do I have a gap tomorrow? => free tomorrow
What's on my to-do list? => tasks
I need to buy milk tomorrow => task buy milk | tomorrow
I have to hand in my essay by Monday => task hand in my essay | by Monday
Add call the bank to my tasks => task call the bank | none
Remind me to water the plants at 7 => remind water the plants | at 7
In 20 minutes tell me to stretch => remind stretch | in 20 minutes
I finished my workout => done workout
I've sent the email => done send the email
Forget about the milk task => delete buy milk
Remember I don't take calls before 10 => remember I don't take calls before 10
My exam is on Friday and I'm so nervous => note has an exam on Friday and is nervous
I love playing chess with my sister => note loves playing chess with their sister
What do you know about me? => facts
How was my week? => summary week
Did I keep my habits today? => summary today
I get up at 6, work from 9 to 5 and go to bed at 11 => routine
Add piano every Monday at 5 pm => add piano
Move lunch to 1:30 => change lunch
Do yoga on Thursday as well => change yoga
Put yoga on every day => change yoga
No yoga on Fridays => change yoga
Yoga should end at 8 => change yoga
Take swimming out of my routine => delete swimming
What's the date? => time
How can I focus better? => chat
Why didn't you do that? => chat
Can you hear me? => chat
I'm so tired of yoga lately => chat
Why is sleep important? => chat
Assistant: Yoga from 7 PM to 8 PM on Tuesday. User: start it an hour earlier => change yoga
Assistant: Yoga from 7 PM to 8 PM on Tuesday. User: cancel it => delete yoga
Assistant: Saved: call Dad at 9 AM tomorrow. User: no, make it 10 => change call Dad
Assistant: On Monday you have work. User: and on Sunday? => schedule sunday
Assistant: What time is guitar? User: actually forget it => chat
"""

# LINES is the number of times in the message, because a small model can otherwise repeat the table.
ROUTINE_GRAMMAR = r'''
root ::= line{1,LINES} "end"
line ::= days " | " time " | " time " | " activity "\n"
days ::= "every day" | "weekdays" | "weekends" | name (", " name){0,6}
name ::= "Monday" | "Tuesday" | "Wednesday" | "Thursday" | "Friday" | "Saturday" | "Sunday"
time ::= [0-9a-zA-Z:. ]{1,20}
activity ::= [^|\n]{2,60}
'''

READ_ROUTINE = """Turn the user's description of their day into a table. One line per activity, in the order they said it:
days | start | end | activity

Copy times exactly as the user wrote them. Write none when no end time is given. Write every day unless they name days. Leave out anything without a time. Finish with end.

Example: On weekdays I get up at 6:30, work from 9 to 5 and have dinner at 8. Gym on Saturday from 10 to 11 am.
weekdays | 6:30 | none | Get up
weekdays | 9 | 5 | Work
weekdays | 8 | none | Dinner
Saturday | 10 am | 11 am | Gym
end
"""
