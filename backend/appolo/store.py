"""APPOLO's memories: the tables, and everything that reads or changes them. Works on PostgreSQL (laptop) and SQLite (phone).

Only service.py calls this, after checking. No text from a model is ever part of the SQL.
"""
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone

from backend.appolo.schema import CATEGORIES, ENTITY_KINDS, RELATIONS, STATUSES, TYPES
from backend.appolo.words import keys

ERASE_AFTER = timedelta(30)  # how long a forgotten memory can still be brought back


def _in(values) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


# One list of steps for both databases. {words} differs: each has its own way of indexing text. Never change a step that was released; add one.
MIGRATIONS = [[
    f"""CREATE TABLE memories (
        id {{id}} PRIMARY KEY,
        type TEXT NOT NULL CHECK (type IN {_in(TYPES)}),
        category TEXT NOT NULL CHECK (category IN {_in(CATEGORIES)}),
        subject TEXT NOT NULL, predicate TEXT NOT NULL, object TEXT NOT NULL,
        content TEXT NOT NULL CHECK (trim(content) <> ''),
        reason TEXT,
        negated {{bool}} NOT NULL, uncertain {{bool}} NOT NULL,
        confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN {_in(STATUSES)}),
        starts {{date}}, ends {{date}}, clock TEXT, relation TEXT NOT NULL DEFAULT 'on' CHECK (relation IN {_in(RELATIONS)}), repeats TEXT, time_words TEXT,
        about TEXT NOT NULL,
        said TEXT NOT NULL, read_by TEXT NOT NULL CHECK (read_by IN ('rules', 'local', 'cloud', 'user')),
        version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
        created {{stamp}} NOT NULL, changed {{stamp}} NOT NULL, used {{stamp}},
        CHECK (ends IS NULL OR starts IS NOT NULL AND ends >= starts))""",
    "CREATE INDEX memories_by_time ON memories (starts, ends) WHERE status = 'active'",
    "CREATE INDEX memories_by_category ON memories (category, status)",
    "CREATE INDEX memories_by_about ON memories (about)",
    f"""CREATE TABLE entities (
        id {{id}} PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE CHECK (key <> ''),
        kind TEXT NOT NULL CHECK (kind IN {_in((*ENTITY_KINDS, 'topic'))}))""",
    """CREATE TABLE memory_entities (
        memory {id} NOT NULL REFERENCES memories (id) ON DELETE CASCADE, entity {id} NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
        PRIMARY KEY (memory, entity))""",
    "CREATE INDEX memories_of_entity ON memory_entities (entity)",
    """CREATE TABLE memory_links (
        memory {id} NOT NULL REFERENCES memories (id) ON DELETE CASCADE, other {id} NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('related', 'conflicts', 'replaces')), created {stamp} NOT NULL,
        PRIMARY KEY (memory, other, kind), CHECK (memory <> other))""",
    "CREATE INDEX links_to_memory ON memory_links (other)",
    """CREATE TABLE memory_versions (
        memory {id} NOT NULL REFERENCES memories (id) ON DELETE CASCADE, version INTEGER NOT NULL,
        was {json} NOT NULL, why TEXT NOT NULL, changed {stamp} NOT NULL,
        PRIMARY KEY (memory, version))""",
    """CREATE TABLE turns (
        id {serial}, role TEXT NOT NULL CHECK (role IN ('user', 'assistant')), content TEXT NOT NULL, created {stamp} NOT NULL, read_by TEXT)""",
    "{words}",
]]
COLUMNS = ("id type category subject predicate object content reason negated uncertain confidence status starts ends clock relation repeats time_words about said read_by "
           "version created changed used").split()
CHANGEABLE = {"type", "category", "subject", "predicate", "object", "content", "reason", "negated", "uncertain", "confidence", "status", "starts", "ends", "clock", "relation",
              "repeats", "time_words", "about", "said", "read_by"}
TABLES = ("memories", "entities", "memory_entities", "memory_links", "memory_versions", "turns")


class Memories:
    def __init__(self, db):
        """db is sqlite.Sqlite or postgres.Postgres."""
        self.db = db
        self.prepare(MIGRATIONS)

    @property
    def kind(self) -> str:
        return self.db.kind

    # ---- Tables and versions
    def version(self) -> int:
        self.db.run("CREATE TABLE IF NOT EXISTS appolo (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        rows = self.db.all("SELECT value FROM appolo WHERE name = 'version'")
        return int(rows[0]["value"]) if rows else 0

    def prepare(self, migrations: list[list[str]]):
        """Brings the tables up to date, one version at a time. A step that fails leaves everything as it was."""
        at = self.version()
        if at > len(migrations):
            raise RuntimeError("APPOLO's memories come from a newer version of Kronos. Please update Kronos.")
        for number, steps in enumerate(migrations[at:], at + 1):
            with self.db.transaction():
                for step in steps:
                    for statement in self.db.fill(step):
                        self.db.run(statement)
                self.db.run("INSERT INTO appolo VALUES ('version', ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value", str(number))

    # ---- Reading
    def get(self, id: str) -> dict | None:
        rows = self.db.all(f"SELECT {', '.join(COLUMNS)} FROM memories WHERE id = ?", id)
        return self._with_entities(rows)[0] if rows else None

    def many(self, where: str = "status = 'active'", *values, order: str = "changed DESC, id", limit: int = 500) -> list[dict]:
        """where is always written in this package, never taken from a message or a model."""
        rows = self.db.all(f"SELECT {', '.join(COLUMNS)} FROM memories m WHERE {where} ORDER BY {order} LIMIT {int(limit)}", *values)
        return self._with_entities(rows)

    def _with_entities(self, rows: list[dict]) -> list[dict]:
        names = {r["id"]: ([], []) for r in rows}
        ids = list(names)
        for at in range(0, len(ids), 200):
            some = ids[at:at + 200]
            for e in self.db.all(f"SELECT x.memory, e.name, e.kind FROM memory_entities x JOIN entities e ON e.id = x.entity WHERE x.memory IN ({', '.join('?' * len(some))}) ORDER BY e.name", *some):
                names[e["memory"]][e["kind"] == "topic"].append({"name": e["name"], "kind": e["kind"]})
        return [{**r, "entities": names[r["id"]][0], "topics": [t["name"] for t in names[r["id"]][1]]} for r in rows]

    def search(self, words: list[str], topics: list[str], where: str = "status = 'active'", *values, limit: int = 60) -> list[dict]:
        """Memories that hold any of the words (in any form), are about an entity with that name, or belong to a topic. Each has "hits": what it matched."""
        hits: dict[str, set[str]] = {}
        for word in words:
            for row in self.db.matching(word):
                hits.setdefault(row["id"], set()).add(word)
            for row in self.db.all("SELECT x.memory AS id FROM memory_entities x JOIN entities e ON e.id = x.entity WHERE e.key = ? OR e.key LIKE ?", key(word), f"% {key(word)}"):
                hits.setdefault(row["id"], set()).add(word)
        for topic in topics:
            for row in self.db.all("SELECT x.memory AS id FROM memory_entities x JOIN entities e ON e.id = x.entity WHERE e.key = ?", f"topic {topic}"):
                hits.setdefault(row["id"], set()).add(f"topic {topic}")
            for row in self.db.matching(topic):
                hits.setdefault(row["id"], set()).add(f"topic {topic}")
        ids = sorted(hits, key=lambda i: -len(hits[i]))[:400]
        found = []
        for at in range(0, len(ids), 200):
            some = ids[at:at + 200]
            found += self.many(f"m.id IN ({', '.join('?' * len(some))}) AND {where}", *some, *values)
        return sorted(({**m, "hits": hits[m["id"]]} for m in found), key=lambda m: (-len(m["hits"]), -m["confidence"]))[:limit]

    def about(self, about: str) -> list[dict]:
        return self.many("about = ? AND status = 'active'", about)

    def versions(self, id: str) -> list[dict]:
        rows = self.db.all("SELECT version, was, why, changed FROM memory_versions WHERE memory = ? ORDER BY version DESC", id)
        return [{**r, "was": r["was"] if isinstance(r["was"], dict) else json.loads(r["was"])} for r in rows]

    def links(self, id: str) -> list[dict]:
        return self.db.all("SELECT CASE WHEN memory = ? THEN other ELSE memory END AS id, kind FROM memory_links WHERE memory = ? OR other = ?", id, id, id)

    # ---- Changing
    def add(self, values: dict, entities: list[dict], topics: list[str], now: datetime) -> str:
        id = str(uuid.uuid4())
        row = {**values, "id": id, "version": 1, "status": "active", "created": now, "changed": now, "used": None}
        with self.db.transaction():
            self.db.run(f"INSERT INTO memories ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})", *(row[c] for c in COLUMNS))
            self._name(id, entities, topics)
            for other in self._related(id, entities):
                self.link(id, other, "related", now)
        return id

    def update(self, id: str, changes: dict, why: str, now: datetime, entities: list[dict] | None = None, topics: list[str] | None = None):
        """Keeps what it was as an earlier version."""
        if set(changes) - CHANGEABLE:
            raise ValueError("Unknown field.")
        with self.db.transaction():
            old = self.get(id)
            if not old:
                raise ValueError("That memory isn't there any more.")
            was = {k: v for k, v in old.items() if k in CHANGEABLE or k in ("entities", "topics")}
            self.db.run("INSERT INTO memory_versions (memory, version, was, why, changed) VALUES (?, ?, ?, ?, ?)", id, old["version"], json.dumps(was, ensure_ascii=False), why, now)
            names = list(changes)
            self.db.run(f"UPDATE memories SET {''.join(f'{n} = ?, ' for n in names)}version = version + 1, changed = ? WHERE id = ?", *(changes[n] for n in names), now, id)
            if entities is not None:
                self.db.run("DELETE FROM memory_entities WHERE memory = ?", id)
                self._name(id, entities, topics or [])

    def link(self, id: str, other: str, kind: str, now: datetime):
        self.db.run("INSERT INTO memory_links (memory, other, kind, created) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING", id, other, kind, now)

    def touch(self, ids: list[str], now: datetime):
        if ids:
            self.db.run(f"UPDATE memories SET used = ? WHERE id IN ({', '.join('?' * len(ids))})", now, *ids)

    def erase(self, id: str):
        """For good, with its versions and links."""
        with self.db.transaction():
            self.db.run("DELETE FROM memories WHERE id = ?", id)
            self.db.run("DELETE FROM entities WHERE id NOT IN (SELECT entity FROM memory_entities)")

    def erase_old(self, now: datetime) -> int:
        old = self.db.all("SELECT id FROM memories WHERE status = 'forgotten' AND changed < ?", now - ERASE_AFTER)
        for row in old:
            self.erase(row["id"])
        return len(old)

    def _name(self, id: str, entities: list[dict], topics: list[str]):
        for name, kind, k in [*((e["name"], e["kind"], key(e["name"])) for e in entities), *((t.lower(), "topic", f"topic {t.lower()}") for t in topics)]:
            if not k.strip():
                continue
            self.db.run("INSERT INTO entities (id, name, key, kind) VALUES (?, ?, ?, ?) ON CONFLICT (key) DO NOTHING", str(uuid.uuid4()), name, k, kind)
            self.db.run("INSERT INTO memory_entities (memory, entity) SELECT ?, id FROM entities WHERE key = ? ON CONFLICT DO NOTHING", id, k)

    def _related(self, id: str, entities: list[dict]) -> list[str]:
        """Other memories about the same person or thing."""
        found = []
        for e in entities:
            found += [r["id"] for r in self.db.all(
                "SELECT m.id FROM memory_entities x JOIN entities e ON e.id = x.entity JOIN memories m ON m.id = x.memory WHERE e.key = ? AND m.id <> ? AND m.status = 'active' "
                "ORDER BY m.changed DESC LIMIT 8", key(e["name"]), id)]
        return list(dict.fromkeys(found))[:12]

    # ---- The conversation, apart from the memories
    def say(self, role: str, content: str, now: datetime, read_by: str | None = None) -> dict:
        row = self.db.all("INSERT INTO turns (role, content, created, read_by) VALUES (?, ?, ?, ?) RETURNING id", role, content, now, read_by)[0]
        return {"id": row["id"], "role": role, "content": content, "stopped": False, "source": read_by}

    def turns(self, limit: int = 100) -> list[dict]:
        seen = self.db.all("SELECT value FROM appolo WHERE name = 'turns_from'")
        rows = self.db.all("SELECT id, role, content, read_by AS source FROM turns WHERE id > ? ORDER BY id DESC LIMIT ?", int(seen[0]["value"]) if seen else 0, limit)
        return [{**r, "stopped": False} for r in reversed(rows)]

    def hide_turns(self):
        """Starts a new conversation. The old one stays in the database."""
        last = self.db.all("SELECT coalesce(max(id), 0) AS id FROM turns")[0]["id"]
        self.db.run("INSERT INTO appolo VALUES ('turns_from', ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value", str(last))

    def clear_turns(self):
        self.db.run("DELETE FROM turns")

    # ---- Copies
    def export(self) -> dict:
        tables = {t: [{k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in row.items() if k != "words"} for row in self.db.all(f"SELECT * FROM {t}")] for t in TABLES}
        return {"appolo": self.version(), "saved": datetime.now(timezone.utc).isoformat(), "tables": tables}

    def load(self, copy: dict):
        """Fills an empty store from export(). Used to restore a backup, and to move from SQLite to PostgreSQL."""
        if copy.get("appolo") != self.version() or set(copy.get("tables", {})) != set(TABLES):
            raise ValueError("That isn't a copy of APPOLO's memories, or it comes from another version.")
        with self.db.transaction():
            if self.db.all("SELECT 1 AS x FROM memories LIMIT 1"):
                raise ValueError("There are memories here already.")
            self.clear_turns()
            for table in TABLES:
                known = {r["name"] for r in self.db.columns(table)}
                for row in copy["tables"][table]:
                    if not set(row) <= known:
                        raise ValueError("The copy has unknown fields.")
                    names = list(row)
                    self.db.run(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                                *(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else bool(v) if k in ("negated", "uncertain") else v for k, v in row.items()))
            self.db.after_load()


def key(name: str) -> str:
    """The same for "Laptop", "my laptop" and "laptops"."""
    return " ".join(sorted(keys(name))) or re.sub(r"\W+", " ", name.lower()).strip()
