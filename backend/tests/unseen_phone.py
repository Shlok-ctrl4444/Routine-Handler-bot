"""Messages written before looking at how the phone's rules handle them. (message, pattern the answer must match, or None for chat)"""
UNSEEN = {
    "student a": [
        ("whats up next for me", r"study"), ("yo what do i have going on today", r"Today you have"), ("what time do i wake up", r"Wake up at 7"),
        ("could you remind me to charge my laptop at 9 tonight", r"charge my laptop at 9 PM today"),
        ("i should buy a birthday card for priya by sunday", r"birthday card.*Sunday"), ("what are all my tasks", r"2 open"),
        ("i bought the birthday card", r"ticked off"), ("shift gym to 8 pm", r"gym from 8 PM"), ("yes do it", r"^Saved"),
        ("when's gym again", r"Gym from 8 PM"), ("cancel gym on wednesday", r"gym .*Monday and Friday"), ("yep", r"^Saved"),
        ("do i have time for a nap at 3:30", r"free|nothing"), ("tell me a joke", None), ("i feel like giving up", None)],
    "student b": [
        ("schedule for thursday please", r"Thursday"), ("put meditation at 6:30 am every day", r"[Mm]editation at 6:30 AM every day"), ("save", r"^Saved"),
        ("make meditation 15 minutes long", r"6:30 AM to 6:45 AM"), ("yes", r"^Saved"), ("actually get rid of meditation", r"take meditation"), ("ok", r"^Saved"),
        ("set an alarm for 5 pm to take out the trash", r"trash at 5 PM"), ("move that to 6", r"trash at 6 PM"), ("am i doing anything at 5 tomorrow", r"study"),
        ("how much of my routine did i do this week", r"last seven days"), ("lunch done", r"marked lunch"), ("what's the time", r"3:20 PM"),
        ("who won the world cup in 2010", None), ("what should i cook tonight", None)],
    # Written after the misses above were fixed, and run once before any other change
    "student c": [
        ("read out my plan", r"Today you have"), ("anything on my calendar tomorrow", r"."), ("what's my first thing tomorrow", r"[Ww]ake up"),
        ("remind me to submit the form at half past five", r"submit the form at 5:30 PM"), ("change it to six", r"6 PM"),
        ("i have a haircut on saturday at 11", r"haircut at 11 AM on Saturday"), ("do i have college on friday", r"College|college"),
        ("push study by 30 minutes", r"study from 4:30 PM to 7 PM"), ("go ahead", r"^Saved"), ("no gym this friday", r"gym|Gym"), ("nope", r"didn't save"),
        ("finished studying", r"marked study"), ("remember my locker code is 4412", r"locker code"), ("what do you know about me", r"4412"),
        ("how do i learn guitar fast", None), ("that was a rough day", None)],
    "student d": [
        ("when am i free today", r"free"), ("add reading before bed at 10:30 pm", r"[Rr]eading.*10:30 PM"), ("yes please save that", r"^Saved"),
        ("reading should only be on weekdays", r"reading.* on weekdays"), ("sure", r"^Saved"), ("delete the reading one", r"take reading"), ("cancel", r"didn't save"),
        ("buy eggs tomorrow", r"eggs tomorrow"), ("tasks", r"eggs"), ("got the eggs", r"ticked off"), ("what's happening on sunday", r"Sunday you have"),
        ("wake me up at 6 tomorrow", r"6 AM tomorrow"), ("why is the sky blue", None), ("i miss my dog", None)],
}
