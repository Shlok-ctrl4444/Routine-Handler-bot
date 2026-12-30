"""Words: comparing them, what they are about, and turning "Likes tea" into "You like tea". No model involved."""
import re

STOP = set("""a an the my your our their his her its i me you we us they he she it this that these those is are was were be been being am do does did done doing have has had
having to of for from in on at by with about into and or but so if then than as not no don't doesn't didn't isn't can't won't never will would shall should can could may might
must just also too very really some any there here what which who whom when where why how many much know knows tell remember memory memories remind say said please
want wants wanted like likes love loves prefer prefers hate hates dislike dislikes need needs thing things something anything everything
get got go going today tomorrow yesterday tonight currently ever im ive id ill let lets us one ones im i'm i've i'd i'll what's whats who's name's use uses used feel feels
think plan plans planned planning intend topic topics kind kinds type types stuff information info details detail save saved store stored note noted""".split())

# A few everyday topics, so "programming" finds CUDA without a model. The cloud and local models name topics themselves.
TOPICS = {
    "programming": "programming coding code software developer cuda python java javascript typescript rust golang c++ cpp c# sql react django flask kotlin swift opencl algorithm algorithms "
                   "leetcode git github docker kubernetes linux api html css pytorch tensorflow compiler hackathon codefest",
    "finance": "finance quant quantitative trading stocks stock invest investing investment budget money bank savings loan rent salary tax taxes crypto hft",
    "food": "food eat cook cooking pancakes pancake coffee tea pizza breakfast lunch dinner snack restaurant recipe fruit vegetables vegetarian vegan milk bread rice pasta "
            "chocolate sushi biryani dosa cheese spicy peanuts mushrooms drink juice",
    "fitness": "gym workout running run jog jogging yoga exercise marathon swimming swim cycling football cricket basketball tennis badminton sport sports",
    "health": "health doctor dentist medicine vitamins allergic allergy sleep hospital medication headache diet",
    "study": "study assignment exam exams homework class lecture college university school course semester thesis professor lab project test quiz revision",
    "work": "work job office meeting boss manager client deadline internship interview colleague presentation report",
    "travel": "travel trip flight train visit vacation holiday airport hotel passport visa tour",
    "music": "music song songs guitar piano band concert singing sing drums album playlist",
    "family": "family mom mother mum dad father sister brother son daughter wife husband cousin uncle aunt grandma grandpa grandmother grandfather parents",
    "technology": "laptop phone computer pc tablet gpu ram cpu ssd keyboard monitor headphones charger wifi router printer processor",
}
TOPIC_OF = {}
for _topic, _words in TOPICS.items():
    for _word in _words.split():
        TOPIC_OF.setdefault(_word, set()).add(_topic)

DEVICES = r"laptop|computer|pc|desktop|phone|mobile|tablet|ipad|watch|tv|monitor|keyboard|mouse|headphones?|earbuds|router|printer|camera|console|car|bike|scooter|server"


def stem(word: str) -> str:
    w = word.lower().replace("’", "'").removesuffix("'s").replace("'", "")
    for end, short in (("ies", "y"), ("sses", "ss"), ("shes", "sh"), ("ches", "ch"), ("xes", "x")):
        if w.endswith(end) and len(w) > len(end) + 1:
            return w[:-len(end)] + short
    if w.endswith("ings") and len(w) > 6:  # mornings, like morning
        w = w[:-1]
    if w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        w = w[:-1]
    else:
        return w.removesuffix("e") if len(w) > 4 else w
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "ls":
        w = w[:-1]
    return w.removesuffix("e") if len(w) > 4 else w


def split(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*(?:\+\+|#)?", text)


def keys(text: str) -> set[str]:
    """The words that carry the meaning, in a form that can be compared."""
    text = re.sub(r"(\d)\s+([GMTK]B|kg|km|cm|GHz)\b", r"\1\2", text, flags=re.I)
    return {stem(w) for w in split(text) if w.lower().replace("’", "'") not in STOP}


def topics(text: str) -> list[str]:
    found = {t for w in split(text) for form in {w.lower(), w.lower().rstrip("s")} for t in TOPIC_OF.get(form, ())}
    return sorted(found)


NEGATIVE = re.compile(r"\b(?:not|never|no longer|cannot|neither|nor|none|nothing|can'?t|won'?t|\w+n['’]t|dont|doesnt|didnt|isnt|wont|no (?!problem|worries|doubt)\w+)\b", re.I)
# Words that carry a "not" inside them.
AGAINST = re.compile(r"\b(?:dislikes?|hates?|hated|detests?|despises?|avoids?|stop(?:ped|s)?|quits?|refuses?|without|except)\b", re.I)
UNSURE = re.compile(r"\b(?:i think|pretty sure|fairly sure|almost sure|i guess|i believe|i suppose|maybe|perhaps|probably|possibly|might|may be|not sure|not certain|unsure|if i remember (?:correctly|right)|i'm guessing|"
                    r"apparently|seems?|as far as i know)\b", re.I)


# ---- Speaking to the user
_BARE = {"has": "have", "is": "are", "was": "were", "does": "do", "goes": "go", "doesn't": "don't", "isn't": "aren't", "hasn't": "haven't", "wasn't": "weren't", "can't": "can't"}
_FULL = {"have": "has", "am": "is", "are": "is", "be": "is", "do": "does", "go": "goes", "don't": "doesn't", "haven't": "hasn't", "can't": "can't", "can": "can", "will": "will",
         "won't": "won't", "must": "must", "was": "was", "used": "used", "never": "never", "always": "always"}
_FLIP = {"my": "your", "mine": "yours", "me": "you", "myself": "yourself", "i": "you", "i'm": "you're", "i've": "you've", "i'd": "you'd", "i'll": "you'll", "am": "are"}


def third(verb: str) -> str:
    """like -> likes"""
    v = verb.lower()
    if v in _FULL:
        return _FULL[v]
    if v.endswith(("s", "sh", "ch", "x", "z", "o")):
        return v + "es"
    return v[:-1] + "ies" if v.endswith("y") and v[-2:-1] not in "aeiou" else v + "s"


def plain(verb: str) -> str:
    """likes -> like"""
    v = verb.lower()
    if v in _BARE:
        return _BARE[v]
    if v in _FULL.values() or not v.endswith("s") or v.endswith("ss"):
        return v
    if v.endswith("ies") and len(v) > 4:
        return v[:-3] + "y"
    return v[:-2] if v.endswith(("shes", "ches", "xes", "sses", "zzes", "oes")) else v[:-1]


def to_you(text: str) -> str:
    """"my laptop" becomes "your laptop"."""
    text = re.sub(r"\bi was\b", "you were", text, flags=re.I)

    def swap(m):
        new = _FLIP[m[0].lower().replace("’", "'")]
        return new.capitalize() if m[0][0].isupper() and m[0] not in ("I", "I'm", "I've", "I'd", "I'll", "I’m") and m.start() == 0 else new
    return re.sub(r"\b(?:I['’](?:m|ve|d|ll)|my|mine|me|myself|I|(?<!\d )am)\b", swap, text, flags=re.I)


def lower_first(text: str) -> str:
    first = text.split(" ", 1)[0]
    return text if first[1:] != first[1:].lower() or first == "I" else text[:1].lower() + text[1:]


def upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def joined(parts: list[str], word: str = "and") -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" {word} " + parts[-1] if parts else ""
