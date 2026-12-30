"""Looks after APPOLO's memories on the laptop. Close Kronos first.

    .venv\\Scripts\\python -m backend.appolo.manage check
    .venv\\Scripts\\python -m backend.appolo.manage backup
    .venv\\Scripts\\python -m backend.appolo.manage restore data\\backups\\<file>.json
    .venv\\Scripts\\python -m backend.appolo.manage move        (from the SQLite file to PostgreSQL)
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from backend.appolo import postgres
from backend.appolo.companion import on_laptop, passwords
from backend.appolo.sqlite import Sqlite
from backend.appolo.store import Memories
from backend.brain.model import ROOT


def save(memories: Memories, folder: Path, why: str) -> Path:
    file = folder / "backups" / f"appolo-{datetime.now():%Y-%m-%d-%H%M%S}-{why}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(memories.export(), ensure_ascii=False, indent=1), encoding="utf-8")
    return file


def restore(memories: Memories, file: Path, folder: Path) -> Path | None:
    """Replaces the memories with a copy. What was there is saved first, and comes back if the copy can't be used."""
    copy = json.loads(Path(file).read_text(encoding="utf-8"))
    before = save(memories, folder, "before-restore") if memories.many("1 = 1", limit=1) else None
    with memories.db.transaction():
        memories.db.run("DELETE FROM memories")
        memories.db.run("DELETE FROM entities")
        memories.load(copy)
    return before


def move(folder: Path, target) -> int:
    """Copies the memories from the file to PostgreSQL and checks them. The file stays, under another name."""
    file = folder / "appolo.db"
    old, new = Memories(Sqlite(file)), Memories(target)
    new.load(json.loads(json.dumps(old.export())))
    count = len(new.many("1 = 1", limit=100000))
    if count != len(old.many("1 = 1", limit=100000)):
        raise RuntimeError("Some memories are missing in PostgreSQL. Nothing was changed.")
    old.db.close()
    file.rename(folder / f"appolo-moved-{datetime.now():%Y-%m-%d-%H%M%S}.db")
    return count


def main(arguments: list[str]) -> str:
    folder = Path(os.environ.get("ASSISTANT_DB", ROOT / "data/assistant.db")).parent
    what = arguments[0] if arguments else ""
    if what == "move":
        if not (folder / "appolo.db").exists():
            return "There is no SQLite file to move."
        if not postgres.programs():
            return "PostgreSQL isn't installed. Run: .venv\\Scripts\\pip install -r backend\\requirements.txt"
        target = postgres.Postgres(postgres.Server(folder / "appolo-db", passwords(folder)))
        try:
            return f"Moved {move(folder, target)} memories to PostgreSQL."
        finally:
            target.close()
    if what not in ("check", "backup", "restore") or what == "restore" and len(arguments) != 2:
        return __doc__
    memories = Memories(on_laptop(folder))
    try:
        if what == "backup":
            return f"Saved {save(memories, folder, 'copy')}"
        if what == "restore":
            before = restore(memories, Path(arguments[1]), folder)
            return "Restored." + (f" What was there before is in {before}" if before else "")
        count = {t: memories.db.all(f"SELECT count(*) AS n FROM {t}")[0]["n"] for t in ("memories", "entities", "memory_links", "memory_versions")}
        return f"{memories.kind}, version {memories.version()}: " + ", ".join(f"{n} {t.replace('_', ' ')}" for t, n in count.items())
    finally:
        memories.db.close()


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:]))
    except (postgres.DatabaseError, ValueError, OSError, RuntimeError) as error:
        sys.exit(str(error))
