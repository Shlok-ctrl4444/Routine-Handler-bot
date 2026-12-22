"""What the model is told when it picks an action. It only picks and copies; skill.py does the work."""

# One line, so it takes about a second. The grammar makes any other output impossible.
ACTION_GRAMMAR = r'''
root ::= "schedule " t | "left" | "next" | "when " t | "free " t | "tasks" | "task " t "| " t | "remind " t "| " t | "done " t | "drop " t | "remember " t | "facts" | "summary " t | "routine" | "add " t "| " t "| " t | "move " t "| " t | "remove " t | "time" | "chat"
t ::= [^|\n]{1,90}
'''

PICK = """You route messages for a daily routine assistant. Reply with one action line for the message. Copy times and days exactly as the user wrote them. Write "none" for a missing part.

schedule DAY: read out the plan for a day
left: what remains today
next: what is happening now or next
when ACTIVITY: what time or day an activity is, or how long it takes
free TIME OR DAY: whether they are free, or when they have free time
tasks: list tasks and reminders
task TEXT | WHEN: save something to do once
remind TEXT | WHEN: they ask to be reminded
done ACTIVITY: they finished something
drop TASK: delete a task or reminder
remember FACT: save a lasting fact about the user
facts: what is known about the user
summary PERIOD: how well they kept their habits
routine: they describe several activities of their usual day with times
add ACTIVITY | DAYS | TIME: add one repeating activity
move ACTIVITY | NEW TIME: change the time of a repeating activity
remove ACTIVITY: delete a repeating activity
time: the current time or date
chat: anything else, such as greetings, advice, opinions or general questions

Examples:
What's my day look like? => schedule today
What do I have on Friday? => schedule friday
Do I have anything after lunch? => schedule today
What's still left today? => left
What should I be doing right now? => next
What time is yoga? => when yoga
When do I walk the dog? => when walk the dog
Which days do I have guitar? => when guitar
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
Forget about the milk task => drop buy milk
Remember I don't take calls before 10 => remember I don't take calls before 10
My name is Alex => remember My name is Alex
What do you know about me? => facts
How was my week? => summary week
Did I keep my habits today? => summary today
I get up at 6, work from 9 to 5 and go to bed at 11 => routine
Add piano every Monday at 5 pm => add piano | every Monday | 5 pm
Put reading in my routine from 9 to 10 at night => add reading | none | 9 to 10 at night
Move lunch to 1:30 => move lunch | 1:30
Take swimming out of my routine => remove swimming
What's the date? => time
How can I focus better? => chat
Hello! => chat
Thanks => chat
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
