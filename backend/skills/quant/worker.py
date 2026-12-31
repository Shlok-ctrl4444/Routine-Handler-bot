"""QUANT's own process. It is started when QUANT is opened and ends when it has been closed for a while, so pandas and the rest take no memory otherwise.

It reads one JSON line per request and writes one per answer, in order. It never sees the models' keys, and has no way to reach Kronos's or APPOLO's memories.
"""
import json
import os
import sys


def main(folder: str):
    # Only answers go to the real output. Whatever a library prints goes to the log instead.
    out, sys.stdout = open(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n"), sys.stderr
    send = lambda message: print(json.dumps(message, allow_nan=False, separators=(",", ":")), file=out, flush=True)
    os.environ.setdefault("OMP_NUM_THREADS", "2"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
    from backend.skills.quant.desk import Desk
    desk = Desk(folder, send)
    send({"id": 0, "ok": True, "result": {}})
    for line in sys.stdin: desk.handle(json.loads(line))


if __name__ == "__main__":
    main(sys.argv[1])
