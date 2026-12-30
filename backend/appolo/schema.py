"""What stage 1 (understanding) may hand to stage 2 (checking and saving), and the check itself.

Every reader returns this: the cloud model, the local model and the rules. Nothing else can reach the database.
"""
import re

# What each category is a kind of. Time is not a type of its own: any memory can have a date.
CATEGORIES = {
    "fact": "semantic", "device": "semantic", "preference": "semantic", "opinion": "semantic", "knowledge": "semantic",
    "intention": "prospective", "goal": "prospective", "task": "prospective",
    "event": "episodic",  # one that is still to come is prospective, which stage 2 sees from its date
    "habit": "procedural", "workflow": "procedural",
}
TYPES = ("episodic", "semantic", "prospective", "procedural")
OPERATIONS = ("create", "update", "forget", "complete", "ask", "conflicts", "chat")
ENTITY_KINDS = ("person", "place", "organisation", "device", "thing")
RELATIONS = ("on", "before", "after", "since", "until")
STATUSES = ("active", "done", "replaced", "forgotten")
MAX_MEMORIES = 5


def _object(**properties) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


_TEXT, _MAYBE = {"type": "string"}, {"type": ["string", "null"]}
_LIST = {"type": "array", "items": _TEXT}
MEMORY = _object(
    memory_type={"type": "string", "enum": list(TYPES)},
    category={"type": "string", "enum": list(CATEGORIES)},
    subject=_TEXT, predicate=_TEXT, object=_TEXT,
    normalised_content=_TEXT,
    reason=_MAYBE,
    entities={"type": "array", "items": _object(name=_TEXT, kind={"type": "string", "enum": list(ENTITY_KINDS)})},
    topics=_LIST,
    temporal_context=_MAYBE,  # the user's own words; stage 2 works out the date
    negated={"type": "boolean"}, uncertain={"type": "boolean"},
)
QUERY = _object(categories={"type": "array", "items": {"type": "string", "enum": list(CATEGORIES)}},
                words=_LIST, topics=_LIST, temporal_context=_MAYBE)
UNDERSTANDING = _object(operation_intent={"type": "string", "enum": list(OPERATIONS)}, confidence={"type": "number"},
                        memories={"type": "array", "items": MEMORY}, query=QUERY)

LIMITS = {"subject": 80, "predicate": 80, "object": 300, "normalised_content": 300, "reason": 300, "temporal_context": 80, "name": 80}


class Refused(ValueError):
    """The JSON can't be trusted. Its text is for the log and the tests, not for the user."""


def check(value, schema: dict = UNDERSTANDING, name: str = "answer"):
    """Goes through value field by field. Unknown fields, wrong types and unknown words are refused, and so is anything too long."""
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    real = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    if "number" in kinds:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise Refused(f"{name} must be a number from 0 to 1")
        return value
    if not any(isinstance(value, real[k]) for k in kinds):
        raise Refused(f"{name} must be {' or '.join(kinds)}")
    if isinstance(value, dict):
        if set(value) != set(schema["properties"]):
            raise Refused(f"{name} has the wrong fields: {sorted(set(value) ^ set(schema['properties']))}")
        for key, inner in schema["properties"].items():
            check(value[key], inner, key)
    elif isinstance(value, list):
        if len(value) > 12:
            raise Refused(f"{name} is too long")
        for item in value:
            check(item, schema["items"], name)
    elif isinstance(value, str):
        if "enum" in schema and value not in schema["enum"]:
            raise Refused(f"{name} can't be {value[:40]!r}")
        if len(value) > LIMITS.get(name, 80):
            raise Refused(f"{name} is too long")
        if re.search(r"[\x00-\x08\x0b-\x1f]", value):
            raise Refused(f"{name} has odd characters")
    return value


def memory(category: str, subject: str, predicate: str, object: str, content: str, reason=None, entities=(), topics=(), time=None,
           negated=False, uncertain=False) -> dict:
    return {"memory_type": CATEGORIES[category], "category": category, "subject": subject, "predicate": predicate, "object": object,
            "normalised_content": content, "reason": reason or None, "entities": list(entities), "topics": list(topics),
            "temporal_context": time or None, "negated": negated, "uncertain": uncertain}


def understanding(operation: str, confidence: float, memories=(), categories=(), words=(), topics=(), time=None) -> dict:
    return {"operation_intent": operation, "confidence": confidence, "memories": list(memories),
            "query": {"categories": list(categories), "words": list(words), "topics": list(topics), "temporal_context": time or None}}
