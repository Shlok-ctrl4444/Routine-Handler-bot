"""Stage 1 without a model: reads clear, common sentences at once. When a sentence is not clear, its confidence is low and a model or the user decides.

A memory's content is written about the user without saying "I": "Likes tea", "Finish my assignment", "My laptop has 16GB RAM".
"""
import re

from backend.appolo import dates
from backend.appolo.schema import memory, understanding
from backend.appolo.words import DEVICES, NEGATIVE, STOP, TOPICS, UNSURE, split, stem, third, topics, upper_first

SURE, FAIR, GUESS = 0.95, 0.7, 0.3

ASIDE = re.compile(r"^(?:(?:you know what|guess what|(?:it )?turns out(?: that)?|looks like|honestly|fyi|for the record|so yeah|yo|hi|hello|um+|uh+|er+|hmm+|well|so|okay|ok|please|hey|listen|look|basically|actually|also|and|oh|now|just|like|you know|by the way|btw|can you|could you|would you|will you|"
                   r"i want you to|i need you to|i'd like you to|for me|kindly|quickly)\b[\s,.]*)+", re.I)
FILLER = re.compile(r"(?:(?<=^)|(?<=[\s,]))(?:um+|uh+|you know|i mean|basically|literally|kind of|sort of|kinda|sorta|honestly|to be honest|tbh)\b,?\s*", re.I)
KEEP = re.compile(r"(?:please )?(?:(?:remember|store|save|note|keep|record|memori[sz]e|add|put|write|log|make a note|take a note|make a memory|don'?t forget|do not forget|never forget|don'?t let me forget)\b"
                  r"(?: (?:this|that|it|down|a note|a memory|the fact|(?:in|into|to|as) (?:your |my |the |a )?(?:memory|memories|mind|notes?|brain)))*"
                  r"(?: (?:in|into|to) (?:your |my |the )?(?:memory|memories|mind|notes?))?)[\s,:;-]*(?:that\b|this\b|:)?[\s,:;-]*", re.I)
KEEP_AFTER = re.compile(r"[\s,.;]+(?:please )?(?:(?:remember|store|save|note|keep) (?:this|that|it)(?: (?:in|into|to) (?:your |my |the )?(?:memory|memories|mind|notes?)| down)?|don'?t forget(?: (?:this|that|it))?)[\s.!]*$", re.I)
FORGET = re.compile(r"(?:you don'?t (?:need|have) to (?:remember|keep)|you can (?=forget|delete|bin|scrap|ditch|drop|erase|remove|clear))?\s*(?:forget|delete|bin|scrap|ditch|toss|throw (?:away|out)|remove|erase|clear|drop|get rid of|wipe|don'?t remember|stop remembering|cancel)\b\s*", re.I)
ALL = re.compile(r"(?:everything|all(?: of)?(?: (?:my|the|your))? memor(?:y|ies)|all of (?:it|them)|your memory)\b", re.I)
DONE = re.compile(r"(?:i(?:'ve| have)? (?:just |already |finally )?(?:finished|completed|done|did)\b(?: with)?|mark (?=.+ as (?:done|finished|complete))|(?:just )?(?:finished|completed|done with)\b)\s*(.+)", re.I)
CHAT = re.compile(r"(?:hi|hello|hey|yo|thanks?|thank you.*|thx|good (?:morning|night|evening|afternoon)|bye|goodbye|see you.*|cool|nice|great|wow|lol|awesome|perfect|how are you.*|who are you.*|"
                  r"what(?:'s| is) your name.*|what can you do.*|what do you do.*|are you there.*|can you hear me.*|help)[\s.!?]*", re.I)
QUESTION = re.compile(r"(?:what|whats|which|who|whos|when|whens|where|wheres|why|how|do|does|did|am|is|are|was|were|have|has|had|can(?!')|could|should|would|will|"
                      r"tell me|show|list|read|find|search|look up|remind me (?:what|when|who|where|which|how|about)|do you (?:know|remember)|give me|any)\b", re.I)
CONFLICT = re.compile(r"\b(?:conflict\w*|contradict\w*|inconsisten\w*|clash\w*)\b", re.I)
CHANGE = re.compile(r"(?:update|change|correct|edit|fix|replace|move|reschedule|push|postpone|shift)\b\s*", re.I)
CORRECTION = re.compile(r"^(?:(?:no|nope|sorry|wait|actually|oops|correction|i meant|i mean|not anymore)\b[\s,.:-]*)+(?=\w)", re.I)
NOW = re.compile(r"\b(?:now|these days|from now on|nowadays|instead|any ?more|no longer|currently|has changed|changed to|switched to|upgraded to)\b", re.I)
REASON = re.compile(r",?\s+(?:because(?: of)?|since(?= (?:i|it|my|we|he|she|they|that)\b)|so that|so (?=i (?:can|could|will|don'?t|won'?t)\b)|in order to|as(?= (?:i|it|my) (?:am|is|want|need|have)\b))\s*", re.I)

DO = set("""finish submit call buy send email text message book pay pick drop return clean wash water feed visit meet print order renew collect take get fix write reply bring check study practise practice
prepare pack read learn complete start begin make cook eat drink watch go do attend apply register install update backup back review revise schedule plan ask tell give put turn charge repair cancel
confirm upload download post share sign fill try drive walk run exercise workout work build create test deploy push finalise finalize organise organize sell find search look schedule reschedule join
leave wake sleep move change replace talk speak contact invite wish follow deliver ship pull hand carry lock close open set stop avoid quit bake iron fold vacuum shave trim wear use keep save submit
transfer deposit withdraw claim file verify research solve draft edit publish""".split())
LONG = set("learn study become build master improve start write create develop travel visit save lose gain quit stop launch publish run speak play move earn get found invent retire graduate understand live".split())
PAST = set("""went met bought saw had got ate drank watched visited finished completed started joined left moved lost found won took gave made wrote read sold broke fell ran flew drove slept spent paid
attended graduated passed failed celebrated played cooked booked ordered received sent called spoke talked learned learnt told said was were did came began quit adopted married divorced born hurt injured
forgot remembered cut built installed upgraded applied interviewed travelled traveled hiked swam sang cancelled canceled submitted signed fixed cleaned""".split())
LIKE = r"(?:like|love|enjoy|adore|prefer|hate|dislike|despise|detest|fancy)"
ADVERB = r"(?:(?:really|absolutely|totally|just|also|still|do|kind of|definitely|truly|only|actually|usually|always|generally|mostly|particularly|especially|quite|very much|so|now) )*"
KNOWN_VERBS = set("live work study speak have own use wear drive need play know sleep smoke drink eat follow support weigh take teach go run read write keep prefer belong major watch listen wake cook code don't never no not".split())
OFTEN = r"(?:usually|always|often|normally|generally|typically|regularly|mostly|sometimes|rarely|never|hardly ever)"
JUDGED = re.compile(r"\b(?:great|good|bad|best|worst|better|worse|awful|amazing|terrible|horrible|overrated|underrated|boring|interesting|beautiful|ugly|stupid|useless|useful|nice|cool|fun|annoying|"
                    r"wonderful|fantastic|excellent|delicious|tasty|disgusting|important|unfair|brilliant|awesome|lovely|pointless|difficult|hard|easy|too \w+|more \w+ than|\w+er than)\b", re.I)
LEAD = re.compile(r"^(?:(?:you know what|guess what|(?:it )?turns out|looks like|fyi|for the record|(?:i(?:'ve| have) )?been thinking(?= (?:that )?i\b)|the (?:thing|problem|issue|trouble) is)\b[\s,:]*(?:that )?)+", re.I)
CLAUSE = re.compile(r",\s*(?:so |and |but )?(?:i|i'm|i've|he|she|they|it|we|you|the|my|number|which|evenings?|mornings?)(?:'\w+)?\s|\bso (?:no|i|he|she|they|we|it|that)\b|\bor (?:he|she|they|i|sir)\b", re.I)
WHOLE = 9  # a longer sentence that would be kept word for word goes to a model, if there is one
THING = re.compile(rf"\b(?:{DEVICES})\b", re.I)
AMOUNT = r"\d[\d.,]*\s?(?:[KMGT]B|[GM]Hz|mAh|W|MP|inch(?:es)?|cores?|cc|km|kg|%|hz)"
PART = r"RAM|memory|storage|SSD|hard ?(?:drive|disk)|disk(?: space)?|processor|CPU|GPU|graphics(?: card)?|screen|display|battery|camera|mileage|engine"
PERSON = r"mom|mum|mother|dad|father|brother|sister|son|daughter|wife|husband|girlfriend|boyfriend|partner|fianc[ée]e?|friend|best friend|boss|manager|teacher|professor|uncle|aunt|cousin|grandma|" \
         r"grandpa|grandmother|grandfather|roommate|flatmate|neighbou?r|colleague|doctor|dentist|landlord|mentor|coach"
OCCASION = re.compile(r"\b(?:exam|exams|meeting|appointment|interview|flight|train|party|wedding|deadline|class|test|quiz|presentation|trip|match|concert|call|dinner|lunch|event|birthday|anniversary|"
                      r"hackathon|codefest|lecture|session|surgery|delivery|due date|holiday|vacation|dentist|doctor|viva|submission|festival|conference|movie|show|game)\b", re.I)
IT = re.compile(r"(?:it|that|this|that one|this one|the last one|that memory|this memory|the last memory|them|those)\b", re.I)


# ---------------------------------------------------------------- the whole message

def read(message: str, talked_about: bool = False) -> dict:
    """The meaning of a message, in the form of schema.UNDERSTANDING. talked_about says whether "it" can mean something."""
    said = re.sub(r"\s+", " ", message.replace("’", "'").replace("‘", "'")).strip()
    if CHAT.fullmatch(said):
        return understanding("chat", SURE)
    s = ASIDE.sub("", said).strip()
    if not s:
        return understanding("chat", SURE)
    low = s.lower()

    if CONFLICT.search(low) and (QUESTION.match(low) or said.endswith("?") or re.match(r"(?:check|find|look|are|any)", low)):
        return understanding("conflicts", SURE, categories=_categories(low), words=_content(re.sub(rf"{CONFLICT.pattern}|\b(?:preferences?|memories|opinions?|facts?|habits?|likes|dislikes|check|find|look)\b", " ", s, flags=re.I)))
    if (m := KEEP.match(s)) and not re.match(r"(?:remember|save|store|keep|note|put|add|write)\b\s*(?:when|how|what|who|where|if)\b", low):
        rest = s[m.end():].strip(" .!,")
        if not rest:
            return understanding("create", GUESS)
        if m[0].strip().lower() in ("add", "put", "write", "save", "keep", "log", "store") and not re.match(r"(?:i|my|that|the fact)\b", rest, re.I):
            return _create(re.sub(r"\s+(?:in|into|to) (?:your |my |the )?(?:memory|memories|notes?)$", "", rest, flags=re.I) if re.search(r"(?:memory|memories|notes?)$", rest, re.I)
                           else f"{m[0].strip()} {rest}", explicit=True)
        return _create(rest, explicit=True)
    if m := KEEP_AFTER.search(s):
        return _create(s[:m.start()], explicit=True)
    if m := FORGET.match(s):
        rest = re.sub(r"^(?:about |that |the (?:memory|fact|note)(?: (?:that|about|of|to))? |what(?:ever)? i(?:'ve)? (?:said|told you|mentioned|saved)(?: to you)? about |my memory (?:of|about) |to )+", "", s[m.end():], flags=re.I).strip(" .!?")
        rest = re.sub(r"^(?:everything|anything|all memories|all of it) (?:about|on|related to|to do with|regarding) (?!me\b)", "", rest, flags=re.I)
        if ALL.match(rest):
            return understanding("forget", SURE, words=["*"])
        if not rest or IT.fullmatch(rest):
            return understanding("forget", SURE if talked_about else GUESS)
        return understanding("forget", SURE, words=_content(rest), topics=[])
    if (m := DONE.match(s)) and not said.endswith("?"):
        return understanding("complete", SURE if not IT.fullmatch(m[1].strip(" .!")) or talked_about else GUESS,
                             memories=_create(s, explicit=False)["memories"], words=_content(re.sub(r"\s+as (?:done|finished|complete).*", "", m[1])))
    if m := CHANGE.match(s):
        if u := _change(s[m.end():], talked_about):
            return u
    if m := CORRECTION.match(said):
        rest = said[m.end():].strip()
        inner = _create(re.sub(r"^(?:it'?s|its|that'?s|make it|at|on)\s+", "", rest, flags=re.I) if not re.match(r"(?:my|i)\b", rest, re.I) else rest, explicit=False)
        if re.match(r"(?:my|i|i'm|i've)\b", rest, re.I) and inner["confidence"] >= FAIR:
            return {**inner, "operation_intent": "update"}
        if talked_about and (when := dates.find(rest)) and len(split(rest)) <= 7:
            return understanding("update", SURE, time=when)
    if m := re.match(r"(?:my |the |our )?(.+?) (?:is|was|got|has been|have been|are|were) (?:cancelled|canceled|called off|not happening)\b", s, re.I) or \
            re.match(rf"i (?:don'?t|do not|no longer) have (?:an? |the |my )?(.*{OCCASION.pattern}.*?)(?: any ?more)?[ .!]*$", s, re.I):
        if not said.endswith("?"):
            return understanding("forget", SURE, words=_content(re.sub(r"\b(?:trip|plan|event|visit) (?:to|for|with)\b", " ", dates.without(m[1], dates.find(m[1])), flags=re.I)))
    if said.endswith("?") or QUESTION.match(low) and not re.match(r"(?:will|can|may) \w+ (?:is|was)\b", low):
        return ask(s)
    return _create(s, explicit=False)


def ask(s: str) -> dict:
    low = s.lower().rstrip(" ?.!")
    if re.search(r"\b(?:what|anything|everything|all|list|show)\b.*\b(?:you (?:know|remember|have|stored|saved)|remembered|(?:my|your|the|all) memor(?:y|ies)|about me)\b", low) and not \
            re.search(r"\babout (?!me\b|myself\b)\w+", low) and not _content(re.sub(r"\b(?:list|show|all|stored|saved|remembered|memor(?:y|ies)|give)\b", " ", low)):
        return understanding("ask", SURE, words=["*"])
    if re.search(r"\bhow old am i\b|\bmy age\b", low):
        return understanding("ask", SURE, words=["years"])
    told = re.sub(r"\b(?:what|anything|everything) (?:did|have|had) i (?:say|said|tell|told|mention(?:ed)?|told you|tell you|say to you)(?: you)?\b", " ", s, flags=re.I)
    if told != s:
        s, low = told, told.lower().rstrip(" ?.!")
    when = dates.find(s)
    rest = re.sub(r"\b(?:list|show|give|read|find|search|look|tell|happen\w*|planned|plans?|agenda|schedule|preferences?|opinions?|habits?|goals?|tasks?|intentions?|to-?dos?|facts?|supposed|favou?rite things)\b", " ",
                  dates.without(s, when), flags=re.I)
    words = _content(rest)
    known = [w for w in words if stem(w) in {stem(t) for t in TOPICS}]
    return understanding("ask", SURE if words or when or _categories(low) else FAIR, categories=_categories(low), words=[w for w in words if w not in known],
                         topics=[next(t for t in TOPICS if stem(t) == stem(w)) for w in known], time=when)


def _categories(low: str) -> list[str]:
    """The kinds of memory a question is about. None means any."""
    if re.search(r"\b(?:prefer\w*|favou?rites?|(?:do|don'?t|did|does) i (?:really |even )?(?:like|love|enjoy|hate|dislike|prefer)|(?:things|stuff|foods?|what) i (?:don'?t )?(?:like|love|hate|dislike|enjoy)|like or dislike|dislikes?|likes)\b", low):
        return ["preference", "opinion"]
    if re.search(r"\b(?:opinions?|think of|think about|feel about)\b", low):
        return ["opinion", "preference"]
    if re.search(r"\b(?:habits?|usually|routine|normally|every (?:day|week|morning))\b", low):
        return ["habit", "workflow"]
    if re.search(r"\b(?:goals?|ambitions?|dreams?|aims?)\b", low):
        return ["goal", "intention"]
    if re.search(r"\b(?:tasks?|to-?dos?|(?:have|need|supposed|got) to|should i|must i|pending|deadlines?|due|plans?|planning|planned|goals?|intentions?|(?:want|hope|wish|like|intend|going) to)\b", low) and not re.search(r"\bwould you like\b", low):
        return ["intention", "goal", "task", "event"]
    if re.search(r"\bdid i\b|\bwhat happened\b|\bhave i (?:ever|been)\b", low):
        return ["event"]
    return []


def _content(text: str) -> list[str]:
    seen = {}
    text = re.sub(r"\ballerg(?:y|ies)\b", "allergic", text, flags=re.I)
    for w in split(re.sub(r"\b(?:" + "|".join(["my", "i", "that"]) + r")\b", " ", text, flags=re.I)):
        if w.lower() not in STOP and len(w) > 1 or w.isdigit():
            seen.setdefault(stem(w), w)
    return list(seen.values())[:8]


def _change(rest: str, talked_about: bool) -> dict | None:
    """"change my exam to Monday", "update my laptop RAM to 32GB", "make it Saturday"."""
    m = re.match(r"(.+?)\s+(?:to|from .+? to|until)\s+(.+)$", rest.strip(" .!"), re.I)
    if not m:
        inner = _create(re.sub(r"^(?:that|the fact that)\s+", "", rest), explicit=False)
        return {**inner, "operation_intent": "update"} if inner["confidence"] >= FAIR else None
    what, new = m[1].strip(), m[2].strip()
    if IT.fullmatch(what) and not talked_about:
        return understanding("update", GUESS)
    words = [] if IT.fullmatch(what) else _content(re.sub(r"\b(?:the|date|time|day|of)\b", " ", what, flags=re.I))
    when = dates.find(new) or dates.find(f"at {new}")
    if when and not dates.without(new if dates.find(new) else f"at {new}", when):
        return understanding("update", SURE, words=words, time=when)
    # A new value: the object alone. Stage 2 puts it into the memory it finds.
    return understanding("update", SURE, [memory("fact", "", "", new, new, topics=topics(new))], words=words)


# ---------------------------------------------------------------- one statement or several

def _create(text: str, explicit: bool) -> dict:
    text = FILLER.sub("", text).strip(" .!,;")
    text = re.sub(r",? (?:but )?(?:i'?d|i would|i'll|i) (?:have to|need to|should|must) (?:double[- ]?)?check(?: (?:it|that|again))?$", "", text, flags=re.I)
    text = re.sub(r",? or (?:else\b.*|(?:my )?\w+(?:'ll| will| is going to) (?:kill|be|get|go|have|fail|shout|yell|scold|explode|lose|miss)\b.*)$", "", text, flags=re.I)  # "or sir will kill me"
    text = re.sub(r"^(?:i(?:'ve| have) )?been thinking (?:that )?(?:i should|i could|i might|about|of) ", lambda m: "I want to " if " i " in m[0].lower()[8:] else m[0], text, flags=re.I)
    text = LEAD.sub("", re.sub(r"^(?:that|the fact that)\s+", "", text, flags=re.I))
    if listed := _listed(text):
        return understanding("create", SURE, listed)
    whole = _statement(text, explicit)
    parts = re.split(r"(?:,|;)?\s+(?:and|but)\s+(?:also\s+)?(?:that\s+)?(?=(?:i|i'm|i've|my)\b)|[.;]\s+(?=\w)", text, flags=re.I)
    if len(parts) > 1 and not REASON.search(text):
        each = [_statement(p, explicit) for p in parts[:5]]
        if all(e and e[1] >= FAIR for e in each) and len(parts) <= 5:
            return understanding("create", min(e[1] for e in each), [e[0] for e in each])
        whole = whole and (whole[0], GUESS)
    if not whole:
        return understanding("create" if explicit else "chat", GUESS)
    found, sure = whole
    if len(split(text)) > 28:
        sure = min(sure, FAIR)
    if len(re.findall(r"\b(?:but|although|unless|except|if|which|whereas|while|though)\b", text, re.I)):
        sure = min(sure, FAIR - 0.1)
    if _copied(found, text):
        sure = min(sure, FAIR)
    return understanding("update" if NOW.search(text) and (found["negated"] or found["category"] not in ("task", "event", "intention")) else "create", sure, [found])


def _copied(found: dict, text: str) -> bool:
    """Whether the memory is nearly the sentence itself, so nothing was understood but the kind of thing it is."""
    if found["category"] in ("workflow", "task", "intention", "goal"):
        return False
    words = split(found["normalised_content"])
    return len(words) >= 0.8 * len(split(text)) and (len(words) > WHOLE or bool(CLAUSE.search(found["normalised_content"])))


def _listed(text: str) -> list[dict]:
    """"I have two exams next week, physics on Monday and maths on Thursday" is two memories."""
    m = re.match(r"(?:i have|i've got|there are|my) (?:\w+ )?(\w+?)(?:e?s)?(?: (?:next|this) week| coming up| are| on)?\s?[,:-]? (?:the )?(.+)$", text, re.I)
    if not m or not OCCASION.fullmatch(m[1]):
        return []
    found = []
    for part in re.split(r",\s*(?:and )?|\s+and\s+", m[2]):
        when, week = dates.find(part), re.search(r"\bnext week\b", text, re.I)
        name = re.sub(r"\s+(?:is|exam|test)$", "", dates.without(part, when))
        if not when or not name or len(name.split()) > 4:
            return []
        content = f"{upper_first(name)} {m[1].lower()}"
        found.append(memory("event", "I", "have", content, content, topics=topics(f"{name} {m[1]}"), time=f"{when} next week" if week else when))
    return found if len(found) > 1 else []


def _statement(s: str, explicit: bool) -> tuple[dict, float] | None:
    s = re.sub(r"\bwanna\b", "want to", s.strip(" .!,"), flags=re.I)
    s = re.sub(r"\bgonna\b", "going to", re.sub(r"\bgotta\b", "have to", s, flags=re.I), flags=re.I)
    s = re.sub(r"\bi'd (like|love|prefer|rather)\b", r"I would \1", re.sub(r"\bi'?ve got (?!to\b)", "I have ", s, flags=re.I), flags=re.I)
    s = re.sub(r"^((?:my|the|our) [\w' ]{2,40}?|i) (?:now|currently) (?=\w)", r"\1 ", s, flags=re.I)
    if m := re.match(r"i (?:might|may|could) (?!be\b|have\b|not\b)(?:also )?(\w+ .+)$", s, re.I):
        found = _statement(f"I plan to {m[1]}", explicit)
        return found and ({**found[0], "uncertain": True}, found[1])
    s = re.sub(r"\bi'?ve got to\b|\bi got to\b", "I have to", s, flags=re.I)
    if not s:
        return None
    first = s.split()[0].lower()
    if re.match(r"(?:have to|need to|should|must) \w", s, re.I) or first in PAST - DO - {"was", "were", "did", "said", "told", "born", "hurt"} and re.match(r"\w+ (?!is\b|was\b|are\b)\w", s):
        s = f"I {s[0].lower()}{s[1:]}"  # "gotta call the bank", "met Priya yesterday"
    judged = JUDGED.search(s)
    unsure = bool(UNSURE.search(s)) and not (re.match(r"i (?:think|believe|feel)\b", s, re.I) and judged)
    if unsure:
        s = re.sub(r"^(?:i (?:think|guess|believe|suppose)|maybe|perhaps|probably|possibly|apparently|i'm (?:not sure|guessing)(?: but)?|it seems(?: that)?|not sure but|as far as i know)\b[\s,]*(?:that )?", "", s, flags=re.I)
        s = re.sub(r"\s*\b(?:i think|i guess|i believe|maybe|perhaps|probably|possibly|apparently|if i remember (?:correctly|right)|as far as i know|but i'm not (?:sure|certain))\b,?", "", s, flags=re.I).strip(" ,")
    reason, m = None, REASON.search(s)
    if m and m.start() > 3:
        s, reason = s[:m.start()], re.sub(r"^(?:i (?:want|need|have|hope|would like) to|i (?:can|could|will)|to)\s+", "", s[m.end():].strip(), flags=re.I).strip(" .!")
    elif (m := re.search(r"\s+(?:so as to|for the purpose of)\s+", s)):
        s, reason = s[:m.start()], s[m.end():].strip()
    got = _shape(s, explicit, unsure)
    if not got:
        return None
    found, sure = got
    found["reason"], found["uncertain"] = reason, unsure
    about = f"{s} {reason or ''}"
    found["topics"], found["entities"] = topics(about), _entities(s)
    found["object"], found["normalised_content"] = (re.sub(r"\s+(?=,)", "", re.sub(r"\s+", " ", found[k])).strip(" ,.") for k in ("object", "normalised_content"))
    return (found, sure) if found["normalised_content"] else None


def _shape(s: str, explicit: bool, unsure: bool) -> tuple[dict, float] | None:
    # With several days in one sentence none of them is the memory's own, so they stay in the text.
    when = dates.find(s) if len(dates.every(s)) < 2 else None
    bare = dates.without(s, when)
    if m := re.match(r"to (\w+)\b(.*?),? i (?:always |usually |normally |have to |need to )?(first |start by )?(\w+)\b(.+)$", bare, re.I):  # how something is done
        return memory("workflow", "I", m[1].lower(), m[2].strip(), f"To {m[1].lower()}{m[2]}, {(m[3] or '').lower()}{m[4]}{m[5]}", time=when), SURE
    if m := re.match(r"i(?:'m| am| just)? (?:turned |turn |)(\d{1,3})(?: years old| yrs old| today)?$", s, re.I):
        return memory("fact", "I", "age", m[1], f"Is {m[1]} years old"), SURE
    if m := re.match(r"my (?:biggest |main |lifelong )?(?:dream|goal|aim|ambition) is to (.+)$", s, re.I):
        return memory("goal", "I", "want", m[1], f"Wants to {m[1]}"), SURE
    bare = re.sub(r"\s+(?:now|any ?more|these days|nowadays|currently|instead|too|as well|please)$", "", bare, flags=re.I)
    bare = re.sub(r"^i (?:now|currently) ", "I ", bare, flags=re.I)
    no = r"(?:do not|don'?t|did not|didn'?t|never|no longer)"

    # Something to do: "to finish my assignment", or the verb alone after "remember"
    bare = re.sub(r"^to not ", "not to ", bare, flags=re.I)
    if m := re.match(r"(not )?to (?!be\b)(\w+)(.*)$", bare, re.I):
        verb, rest = m[2].lower(), m[3].strip()
        return memory("task", "I", verb, rest, f"{'Do not ' + verb if m[1] else upper_first(verb)} {rest}", time=when, negated=bool(m[1])), SURE
    if explicit and (m := re.match(r"(?:(don'?t|do not|never) )?(\w+)\b(.*)$", bare)) and m[2].lower() in DO and (m[3].strip() or when) and not re.match(r"\s*(?:is|are|was|has)\b", m[3]):
        verb, rest = m[2].lower(), m[3].strip()
        return memory("task", "I", verb, rest, f"{'Do not ' + verb if m[1] else upper_first(verb)} {rest}", time=when, negated=bool(m[1])), SURE

    if m := re.match(r"i (?:think|feel|believe)(?: that| like)? (.+)$", s, re.I):
        return memory("opinion", "I", "think", m[1], f"Thinks {m[1]}", negated=bool(NEGATIVE.search(m[1]))), SURE
    if m := re.match(r"in my opinion,? (.+)$", s, re.I):
        return memory("opinion", "I", "think", m[1], f"Thinks {m[1]}", negated=bool(NEGATIVE.search(m[1]))), SURE

    # Likes and dislikes. Wanting something is not one: "I want to eat pancakes" says nothing about always.
    if m := re.match(rf"i ({no} )?{ADVERB}(?:({no}) )?{ADVERB}({LIKE})\b(?! to know)\s*(.+)$", s, re.I):
        no_, verb, what = m[1] or m[2], m[3].lower(), re.sub(r"\s+(?:a lot|so much|very much|the most|any ?more|now|too|as well)$", "", m[4], flags=re.I)
        extra = re.match(rf"i .*?\b(only|still)\b.*?\b{verb}\b", s, re.I)
        words = {"like": "Dislikes", "love": "Doesn't love", "enjoy": "Doesn't enjoy", "prefer": "Doesn't prefer", "hate": "Doesn't hate", "dislike": "Doesn't dislike"}
        content = f"{words.get(verb, 'Does not ' + verb) if no_ else upper_first(third(verb))} {'only ' if extra and extra[1].lower() == 'only' else ''}{what}"
        return memory("preference", "I", verb, what, content, negated=bool(no_) or verb in ("hate", "dislike", "despise", "detest")), SURE
    if m := re.match(r"i(?: have|'ve)? (?:really |totally |completely )?(?:gone|went) off (.+?)(?: lately| recently)?$", s, re.I):
        return memory("preference", "I", "no longer like", m[1], f"No longer likes {m[1]}", negated=True), SURE
    if m := re.match(r"i (?:can'?t|cannot|could not|couldn'?t) stand (.+)$", s, re.I):
        return memory("preference", "I", "dislike", m[1], f"Can't stand {m[1]}", negated=True), SURE
    if m := re.match(r"i(?:'m| am) (not )?(?:a (?:big |huge )?fan of|(?:really )?(?:fond of|into)|crazy about|obsessed with) (.+)$", s, re.I):
        return memory("preference", "I", "like", m[2], f"{'Dislikes' if m[1] else 'Likes'} {m[2]}", negated=bool(m[1])), SURE
    if m := re.match(r"my (?:all[- ]time |absolute )?(least )?(favou?rite [\w ]+?) (?:is|are|would be|=) (.+)$", s, re.I):
        name = f"{'least ' if m[1] else ''}{m[2]}"
        return memory("preference", "my", name, m[3], f"My {name} {'are' if re.search(r' are ', s) else 'is'} {m[3]}", negated=bool(m[1])), SURE
    if m := re.match(r"(.+?) (?:is|are) my (?:all[- ]time |absolute )?(least )?(favou?rite(?: [\w ]+)?)$", s, re.I):
        return memory("preference", "my", f"{m[2] or ''}{m[3]}", m[1], f"My {m[2] or ''}{m[3]} is {m[1]}", negated=bool(m[2])), SURE
    if m := re.match(r"i would rather (.+)$", s, re.I):
        return memory("preference", "I", "would rather", m[1], f"Would rather {m[1]}", negated=m[1].lower().startswith("not ")), SURE

    # Wants, plans and duties
    if m := re.match(rf"i ((?:{no}|do not|won'?t|will not) )?(?:(?:really|also|still|just|definitely|always|would|am|have been|'ve been) )*(want|like|love|hope|plan|planning|intend|aim|wish|going|need|have|must|should|will|ought|decided|promised|wanting|hoping|has)"
                     r"(?: (?:to|on|of))? (?:(not) )?(?:to )?(?!be able\b)(.+)$", _im(bare), re.I):
        no_, how, rest = m[1] or m[3], m[2].lower(), m[4]
        verb = re.match(r"\w+", rest)[0].lower() if re.match(r"\w+", rest) else ""
        to = re.search(rf"\b{how}(?: (?:not))? to\b", bare, re.I) or how in ("must", "should", "will", "planning") or how == "going" and re.search(r"going to \w+", bare, re.I)
        tail = rest[len(verb):].strip()
        if how in ("need", "have", "must", "should", "ought", "promised", "has") and to:
            name = f"{'Do not ' + verb if no_ else upper_first(verb)} {tail}"
            if no_ and how in ("have", "need"):
                return memory("fact", "I", f"don't {how} to {verb}", tail, f"Doesn't {how} to {rest}", time=when, negated=True), FAIR
            return memory("task", "I", verb, tail, name, time=when, negated=bool(no_)), SURE
        if how in ("want", "like", "love", "hope", "plan", "planning", "intend", "aim", "wish", "going", "will", "decided", "wanting", "hoping") and (to or how in ("want", "hope", "wish")):
            how = {"planning": "plan", "wanting": "want", "hoping": "hope", "like": "want", "love": "want", "going": "plan", "will": "plan"}.get(how, how)
            if how == "plan" and re.match(r"(?:the |a |my )", rest, re.I) and not to:
                return None
            if no_:
                return memory("intention", "I", f"don't {how}{' to ' + verb if to else ''}", tail if to else rest, f"Doesn't {how} {'to ' if to else ''}{rest}", time=when, negated=True), SURE
            if to and verb == "go" and how == "plan" and not when:
                return memory("intention", "I", "go", tail, f"Go {tail}"), FAIR
            dated = when and not re.search(r"year|\b(?:19|20)\d\d\b|month|someday", when, re.I)
            if to and verb in LONG and not dated:
                return memory("goal", "I", f"{how} to {verb}", tail, f"{upper_first(third(how))} to {rest}", time=when), SURE
            if to:
                return memory("intention", "I", verb, tail, f"{upper_first(verb)} {tail}" if when else f"{upper_first(third(how))} to {rest}", time=when), SURE
            return memory("intention", "I", how, rest, f"{upper_first(third(how))} {rest}", time=when), SURE if explicit else FAIR

    # What usually happens
    if (m := re.match(rf"(?:(?:{OFTEN}),? )?i (?:({OFTEN}) )?(?:(do not|don'?t) )?(?:({OFTEN}) )?(\w+)\b(.*)$", bare, re.I)) and (m[1] or m[3] or re.match(OFTEN, bare, re.I) or when and _repeats(when)):
        often, verb, rest = (m[1] or m[3] or (re.match(OFTEN, bare, re.I) or [""])[0]).lower(), m[4].lower(), m[5].strip()
        if verb not in PAST | {"have", "am", "was"} or often or _repeats(when) and verb in ("have", "read"):
            no_ = m[2] or often in ("never", "rarely", "hardly ever")
            told = f"{often + ' ' if often else ''}{'don' + chr(39) + 't ' + verb if m[2] else third(verb)} {rest}".replace("don't", "doesn't")
            return memory("habit", "I", verb, rest, upper_first(told), time=when, negated=bool(no_)), SURE
    if m := re.match(r"i used to (?!it\b)(.+)$", bare, re.I):
        return memory("event", "I", "used to", m[1], f"Used to {m[1]}", time=when), SURE

    # Things of one's own: "my laptop has 16GB RAM"
    if (m := re.match(rf"(my (?:[\w-]+ ){{0,3}}?(?:{DEVICES}))(?:'s)?\s+(.+)$", s, re.I)) and (got := _device(m[1], m[2], s)):
        return got
    if m := re.match(rf"i (?:have|own|use|drive|ride) (an? |the )?(.*\b(?:{DEVICES})\b.*)$", bare, re.I):
        verb = re.match(r"i (\w+)", bare, re.I)[1].lower()
        return memory("device", "I", verb, (m[1] or "") + m[2], f"{upper_first(third(verb))} {m[1] or ''}{m[2]}"), SURE

    # What is still to come: "my exam is on Friday", "I have a meeting at 3"
    if when and (not _repeats(when) or OCCASION.search(bare)) and (m := re.match(r"(?:i have|there is|there's|we have|i've) (?:an? |the |my |our )?(.+)$", bare, re.I)) and not re.match(r"(?:been|had|to)\b", m[1]):
        return memory("event", "I", "have", m[1], upper_first(m[1]), time=when), SURE
    if when and (m := re.match(r"(my|the|our) (.+?)(?: (?:is|are|starts?|begins?|will be|has been moved|got moved|was|is scheduled|is due|happens|takes place))$", bare, re.I)) and (OCCASION.search(m[2]) or _repeats(when) or not re.search(r"\bname|age\b", m[2])):
        birthday = re.search(r"\b(?:birthday|anniversary|birth ?date|date of birth)\b", m[2], re.I)
        return memory("fact" if birthday else "event", m[1].lower() if m[1].lower() != "the" else "", m[2], when, f"{upper_first(m[1])} {m[2]}", time=when), SURE
    if (m := re.match(r"i(?:'m| am) (going|flying|travelling|traveling|driving|leaving|moving|meeting|visiting|having|seeing|starting|attending|presenting|taking|getting|giving|working|hosting|joining|watching|playing)\b(.*)$", bare, re.I)) and when and not _repeats(when):
        verb, rest = m[1].lower(), m[2].strip()
        base = {"having": "have", "leaving": "leave", "moving": "move", "taking": "take", "getting": "get", "giving": "give", "driving": "drive", "travelling": "travel", "traveling": "travel"}.get(verb, verb[:-3])
        return memory("event", "I", base, rest, f"{upper_first(base)} {rest}", time=when), SURE

    if m := re.match(r"i (can'?t|cannot|can|won'?t|will not) (?!stand\b)(.+)$", bare, re.I):
        how = {"cant": "Can't", "cannot": "Can't", "can": "Can"}.get(m[1].lower().replace("'", ""), "Won't")
        return memory("event" if how == "Won't" else "fact", "I", how.lower(), m[2], f"{how} {m[2]}", time=when, negated=how != "Can"), SURE

    # What happened
    if m := re.match(r"i (?:(?:did not|didn'?t) (\w+)|(?:just |already |finally |once |recently |also )?(\w+))\b(.*)$", bare, re.I):
        no_, verb, rest = m[1], (m[1] or m[2]).lower(), m[3].strip()
        if no_ or (verb in PAST or verb.endswith("ed") and len(verb) > 4 and verb not in ("need",)) and not (verb == "read" and not when):
            return memory("event", "I", verb, rest, f"{'Did not ' + verb if no_ else upper_first(verb)} {rest}", time=when, negated=bool(no_)), SURE
    if m := re.match(r"i have (?:just |already |recently |finally )?(\w+(?:ed|en|t|n))\b (.+)$", bare, re.I):
        return memory("event", "I", m[1], m[2], f"Has {m[1]} {m[2]}", time=when), FAIR

    if explicit and (m := re.match(r"i (?!am\b|was\b|had\b|do\b|did\b|can\b|could\b|would\b|will\b|may\b|might\b|used\b)(\w+) (.+)$", bare, re.I)) and m[1].lower() not in KNOWN_VERBS:
        return memory("fact", "I", m[1].lower(), m[2], f"{upper_first(third(m[1].lower()))} {m[2]}", time=when), FAIR  # any other verb, because they asked for it

    # Facts about the user
    if m := re.match(r"i(?:'m| am) (not |no longer )?(.+)$", s, re.I):
        no_, what = m[1], m[2]
        return memory("fact", "I", "am", what, f"{'Is ' + no_.strip().lower() if no_ else 'Is'} {what}", time=when if when and _repeats(when) else None, negated=bool(no_) or bool(NEGATIVE.search(what))), SURE if explicit or \
            re.match(r"(?:an? |allergic|from|vegetarian|vegan|married|single|\d+|afraid|scared|left|right|colou?r|diabetic|lactose|based|studying|working|majoring|doing)", what, re.I) else FAIR - 0.1
    if m := re.match(r"i (do not |don'?t |no longer |never )?(live|work|study|speak|have|own|use|wear|drive|need|play|know|sleep|smoke|drink|eat|follow|support|weigh|take|teach|go|run|read|write|keep|prefer|belong|major|do|watch|listen|wake|cook|code)\b(.+)$", bare, re.I):
        no_, verb, rest = m[1], m[2].lower(), m[3].strip()
        content = f"{'No longer ' + third(verb) if no_ and 'longer' in no_ else 'Never ' + third(verb) if no_ and 'never' in no_.lower() else 'Doesn' + chr(39) + 't ' + verb if no_ else upper_first(third(verb))} {rest}"
        return memory("fact", "I", verb, rest, content, time=when, negated=bool(no_) or bool(re.match(r"no\b", rest))), SURE
    if m := re.match(r"(?:call me|people call me|i go by) (.+)$", s, re.I):
        return memory("fact", "my", "name", m[1], f"My name is {m[1]}"), SURE
    if m := re.match(rf"(my .+?|[A-Z][\w']+(?: [A-Z][\w']+)?(?:'s [\w ]+?)?|our .+?) (is not|isn'?t|are not|aren'?t|is no longer|is|are|was|has|have|had|lives|works|likes|loves|hates|studies|prefers|does not \w+|doesn'?t \w+|\w+s) (.+)$", bare if not explicit else s):
        who, verb, what = m[1], m[2], m[3]
        mine = re.match(r"(?:my|our)\b", who, re.I)
        person = re.match(rf"my (?:[\w-]+ )?(?:{PERSON})\b", who, re.I)
        if JUDGED.match(what) and verb in ("is", "are") and not mine:
            return memory("opinion", who, verb, what, f"Thinks {who} {verb} {what}"), FAIR
        return memory("fact" if mine or person or not explicit else "knowledge", who, verb, what, upper_first(f"{who} {verb} {what}"), time=when if mine and OCCASION.search(who) else None,
                      negated=bool(NEGATIVE.search(f"{verb} {what}"))), SURE if mine or explicit else FAIR
    if judged := re.match(r"(.+?) (is|are|was|were|isn'?t|aren'?t|is not|are not) (.+)$", s, re.I):
        who, verb, what = judged[1], judged[2].lower(), judged[3]
        if JUDGED.search(what) and not re.match(r"(?:it|that|this|there|he|she|they|you)\b", who, re.I):
            return memory("opinion", who, verb, what, f"Thinks {who} {verb} {what}", negated=bool(NEGATIVE.search(verb))), SURE if explicit else FAIR
        if explicit and not re.match(r"(?:it|that|this|there|he|she|they|you)\b", who, re.I):
            return memory("knowledge", who, verb, what, upper_first(f"{who} {verb} {what}"), negated=bool(NEGATIVE.search(f"{verb} {what}"))), SURE
    if explicit and (m := re.match(r"((?:the |an? )?[\w' -]{2,40}?) (stands for|means|equals|costs|uses|needs|requires|contains|has|have|runs|starts|opens|closes|lives|works) (.+)$", s, re.I)):
        return memory("knowledge", m[1], m[2].lower(), m[3], upper_first(f"{m[1]} {m[2].lower()} {m[3]}"), negated=bool(NEGATIVE.search(s))), SURE
    if explicit and when and OCCASION.search(bare):  # "remember the dentist tomorrow at 4"
        name = re.sub(r"^(?:the|my|an?|about(?: the| my)?) ", "", bare, flags=re.I)
        return memory("event", "", "", name, upper_first(name), time=when), SURE
    return None


def _im(s: str) -> str:
    return re.sub(r"^i(?:'m| am) (?=going|planning|hoping|supposed|wanting)", "I ", re.sub(r"\bsupposed to\b", "have to", s, flags=re.I), flags=re.I)


def _repeats(when: str | None) -> bool:
    return bool(when and re.search(dates._REPEAT, when, re.I))


def _device(name: str, rest: str, s: str) -> tuple[dict, float] | None:
    thing = re.sub(r"^my ", "", name, flags=re.I)
    no = bool(NEGATIVE.search(rest))
    for pattern, order in ((rf"(?:has|have|comes with|is|runs(?: on)?)\s+(?:only |about |just )?({AMOUNT})(?:\s+of)?\s+({PART})\b(.*)", (2, 1)), (rf"({PART})(?: is| has|:)\s+(.+)", (1, 2)),
                           (rf"has (?:an? )?({PART}) of (.+)", (1, 2))):
        if (m := re.match(pattern, rest, re.I)) and not (order == (2, 1) and m[3].strip()):
            part, value = m[order[0]], m[order[1]]
            return memory("device", thing, part, value, f"My {thing} has {value} {part}" if re.match(AMOUNT, value, re.I) else f"My {thing}'s {part} is {value}", negated=no), SURE
    if m := re.match(r"(is not|isn'?t|is no longer|is|has|runs|uses|does not \w+|doesn'?t \w+|broke|needs|costs?|was|\w+s)\b\s*(.*)$", rest, re.I):
        return memory("device", thing, m[1].lower(), m[2], f"My {thing} {m[1].lower()} {m[2]}", negated=no), SURE
    return None


def _entities(s: str) -> list[dict]:
    """Names with a capital letter, people like "my sister" and devices."""
    found = {}
    for m in re.finditer(r"(?<!^)(?<![.!?] )\b([A-Z][\w+#'-]*(?: (?:[A-Z][\w+#'-]*|\d{1,2}\b))*)", s):
        name = re.sub(r"(?: I(?:'\w+)?)+$", "", m[1]).removesuffix("'s")
        if name not in ("I", "I'm", "I've", "I'd", "I'll", "GB", "TB", "MB", "RAM", "SSD") and not re.fullmatch(dates._DAY, name, re.I) and not re.fullmatch(AMOUNT, name, re.I):
            before = s[:m.start()].lower()
            kind = "person" if re.search(rf"(?:\b(?:{PERSON})(?:'s name)?(?: is)?|\b(?:met|call|called|named|name is|with|text|email|meet|ask|tell))\s$", before) else \
                "place" if re.search(r"\b(?:in|to|from|visit|visited)\s$", before) and not re.search(r"(?:talk|speak|listen|write|send|want|reply) to\s$", before) else \
                "organisation" if re.search(r"\b(?:at|joined|join)\s$", before) else "thing"
            found.setdefault(name.lower(), {"name": name, "kind": kind})
    for m in re.finditer(rf"\bmy ((?:[\w-]+ )?(?:{PERSON}))\b", s, re.I):
        found.setdefault(m[1].lower(), {"name": m[1].lower(), "kind": "person"})
    for m in THING.finditer(s):
        found.setdefault(m[0].lower(), {"name": m[0].lower(), "kind": "device"})
    return list(found.values())[:8]
