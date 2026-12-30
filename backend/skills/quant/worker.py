"""QUANT's own process. It is started when QUANT is opened and ends when it has been closed for a while, so pandas and the rest take no memory otherwise.

It reads one JSON line per request and writes one per answer, in order. It never sees the models' keys, and has no way to reach Kronos's or APPOLO's memories.
"""
import json
import logging
import os
import sys
from dataclasses import asdict


def main(folder: str):
    # Only answers go to the real output. Whatever a library prints goes to the log instead.
    out, sys.stdout = open(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n"), sys.stderr
    send = lambda message: print(json.dumps(message, allow_nan=False, separators=(",", ":")), file=out, flush=True)
    os.environ.setdefault("OMP_NUM_THREADS", "2"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
    from backend.skills.quant.engine import TOOLS, Engine, Problem, tidy, versions
    from backend.skills.quant import backtest, formula, indicators, providers, reader
    from backend.skills.quant.store import Store
    current = {"id": 0}
    engine = Engine(Store(folder), lambda text: send({"id": current["id"], "say": text}))

    def about() -> dict:
        return {"datasets": [engine._label(m) for m in engine.store.all()], "experiments": engine.store.experiments(), "strategies": engine.store.strategies(), "now": engine.now}

    def read(text: str) -> dict:
        plan = reader.read(text, engine.now)
        return {"plan": plan, "nameless": plan is None and not engine.now["datasets"] and reader.read(text, {"datasets": ["NIFTY"]}) is not None}

    def catalog() -> dict:
        return {"tools": [{"do": t.do, "section": t.section, "title": t.title, "about": t.about, "ask": t.ask, "params": [{k: v for k, v in asdict(p).items()} for p in t.params]} for t in TOOLS.values()],
                "indicators": [{"name": k, "title": v[0], "settings": v[2]} for k, v in indicators.CATALOG.items()], "functions": formula.FUNCTIONS, "series": formula.SERIES, "help": formula.HELP, "sizing": backtest.SIZING,
                "strategy": asdict(backtest.Strategy()), "providers": [{"id": p.id, "name": p.name, "needs_key": p.needs_key} for p in providers.PROVIDERS.values()], "versions": versions()}

    def saved(what: str, args: dict) -> dict:
        s = engine.store
        if what == "experiment":
            if not (x := s.experiment(int(args["id"]))): raise Problem("That experiment is gone.")
            return {**x["result"], "do": x["do"], "args": x["args"], "experiment": x["id"], "kept": x["kept"], "at": x["at"], "versions": x["versions"], "name": x["name"]}
        if what == "rerun":
            if not (x := s.experiment(int(args["id"]))): raise Problem("That experiment is gone.")
            new = engine.work(x["do"], x["args"])
            gone = {d["id"]: d["version"] for d in x["data"]} != {d["id"]: d["version"] for d in new["data"]}
            same = json.dumps(new["facts"], sort_keys=True) == json.dumps(x["facts"], sort_keys=True)
            new["notes"].insert(0, "Run again: the numbers are exactly the same." if same else "Run again: the numbers differ, because the data has changed since." if gone else "Run again: the numbers differ although the data is the same, so a package or QUANT itself has changed.")
            return new
        if what == "keep": s.keep(int(args["id"]), str(args.get("name", ""))[:120], bool(args.get("kept", True)))
        elif what == "forget": s.forget(int(args["id"]))
        elif what == "save_strategy": s.save_strategy(str(args["name"]).strip()[:80] or "Untitled", backtest.Strategy.read(args["spec"]).spec())
        elif what == "delete_strategy": s.save_strategy(str(args["name"]), None)
        elif what == "delete_data": s.remove(str(args["id"])); engine.now["datasets"] = [d for d in engine.now["datasets"] if d != args["id"]]
        elif what == "use": engine.now["datasets"] = [str(d) for d in args.get("datasets", []) if s.meta(str(d))]
        elif what == "fresh": engine.now.update(datasets=[], strategy=None)
        else: raise Problem("QUANT doesn't know how to do that.")
        return about()

    send({"id": 0, "ok": True, "result": {}})
    for line in sys.stdin:
        request = json.loads(line); id, do, args = request["id"], request["do"], request.get("args") or {}
        current["id"] = id; engine.keys = request.get("keys") or {}
        try:
            result = (about() if do == "about" else catalog() if do == "catalog" else read(str(args["text"])) if do == "read" else saved(do[1:], args) if do.startswith(".") else engine.work(do, args))
            send({"id": id, "ok": True, "result": tidy(result)})
        except (Problem, formula.FormulaError) as error: send({"id": id, "ok": False, "error": str(error)})
        except MemoryError: send({"id": id, "ok": False, "error": "There isn't enough free memory for that. Close other programs, or use a shorter period."})
        except Exception as error:
            logging.exception("%s failed", do)
            send({"id": id, "ok": False, "error": f"That didn't work ({type(error).__name__}). Try a longer period or other settings."})
        finally: engine.keys = {}


if __name__ == "__main__":
    main(sys.argv[1])
