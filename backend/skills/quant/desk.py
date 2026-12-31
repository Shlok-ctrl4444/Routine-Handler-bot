"""Answers QUANT's requests, one after the other. On the laptop worker.py gives them to it in a process of their own, and on the phone pocket.py does inside the app's page."""
import json
import logging
from dataclasses import asdict

from backend.skills.quant import backtest, formula, indicators, providers, reader
from backend.skills.quant.engine import TOOLS, Engine, Problem, tidy, versions
from backend.skills.quant.store import Store


class Desk:
    """`send` gives a message back. `later` names packages that aren't loaded yet, which only happens on the phone."""
    later: frozenset[str] = frozenset()

    def __init__(self, folder: str, send):
        self.send, self.current = send, 0
        self.engine = Engine(Store(folder), lambda text: send({"id": self.current, "say": text}))

    def about(self) -> dict:
        return {"datasets": [self.engine._label(m) for m in self.engine.store.all()], "experiments": self.engine.store.experiments(), "strategies": self.engine.store.strategies(), "now": self.engine.now}

    def read(self, text: str) -> dict:
        plan = reader.read(text, self.engine.now)
        return {"plan": plan, "nameless": plan is None and not self.engine.now["datasets"] and reader.read(text, {"datasets": ["NIFTY"]}) is not None}

    def catalog(self) -> dict:
        return {"tools": [{"do": t.do, "section": t.section, "title": t.title, "about": t.about, "ask": t.ask, "params": [{k: v for k, v in asdict(p).items()} for p in t.params]} for t in TOOLS.values()],
                "indicators": [{"name": k, "title": v[0], "settings": v[2]} for k, v in indicators.CATALOG.items()], "functions": formula.FUNCTIONS, "series": formula.SERIES, "help": formula.HELP, "sizing": backtest.SIZING,
                "strategy": asdict(backtest.Strategy()), "providers": [{"id": p.id, "name": p.name, "needs_key": p.needs_key} for p in providers.PROVIDERS.values()], "versions": versions()}

    def saved(self, what: str, args: dict) -> dict:
        s = self.engine.store
        if what == "experiment":
            if not (x := s.experiment(int(args["id"]))): raise Problem("That experiment is gone.")
            return {**x["result"], "do": x["do"], "args": x["args"], "experiment": x["id"], "kept": x["kept"], "at": x["at"], "versions": x["versions"], "name": x["name"]}
        if what == "rerun":
            if not (x := s.experiment(int(args["id"]))): raise Problem("That experiment is gone.")
            new = self.engine.work(x["do"], x["args"])
            gone = {d["id"]: d["version"] for d in x["data"]} != {d["id"]: d["version"] for d in new["data"]}
            same = json.dumps(new["facts"], sort_keys=True) == json.dumps(x["facts"], sort_keys=True)
            new["notes"].insert(0, "Run again: the numbers are exactly the same." if same else "Run again: the numbers differ, because the data has changed since." if gone else "Run again: the numbers differ although the data is the same, so a package or QUANT itself has changed.")
            return new
        if what == "keep": s.keep(int(args["id"]), str(args.get("name", ""))[:120], bool(args.get("kept", True)))
        elif what == "forget": s.forget(int(args["id"]))
        elif what == "save_strategy": s.save_strategy(str(args["name"]).strip()[:80] or "Untitled", backtest.Strategy.read(args["spec"]).spec())
        elif what == "delete_strategy": s.save_strategy(str(args["name"]), None)
        elif what == "delete_data": s.remove(str(args["id"])); self.engine.now["datasets"] = [d for d in self.engine.now["datasets"] if d != args["id"]]
        elif what == "use": self.engine.now["datasets"] = [str(d) for d in args.get("datasets", []) if s.meta(str(d))]
        elif what == "fresh": self.engine.now.update(datasets=[], strategy=None)
        else: raise Problem("QUANT doesn't know how to do that.")
        return self.about()

    def handle(self, request: dict) -> str | None:
        """Returns nothing, or the name of a package that has to be loaded before the same request can be tried again."""
        id, do, args = request["id"], request["do"], request.get("args") or {}
        self.current, self.engine.keys = id, request.get("keys") or {}
        try:
            result = (self.about() if do == "about" else self.catalog() if do == "catalog" else self.read(str(args["text"])) if do == "read" else self.saved(do[1:], args) if do.startswith(".") else self.engine.work(do, args))
            self.send({"id": id, "ok": True, "result": tidy(result)})
        except (Problem, formula.FormulaError) as error: self.send({"id": id, "ok": False, "error": str(error)})
        except ModuleNotFoundError as error:
            if (package := (error.name or "").split(".")[0]) not in self.later:
                logging.exception("%s failed", do)
                self.send({"id": id, "ok": False, "error": f"QUANT needs a package that isn't installed: {package}."})
            else: return package
        except MemoryError: self.send({"id": id, "ok": False, "error": "There isn't enough free memory for that. Close other programs, or use a shorter period."})
        except Exception as error:
            logging.exception("%s failed", do)
            self.send({"id": id, "ok": False, "error": f"That didn't work ({type(error).__name__}). Try a longer period or other settings."})
        finally: self.engine.keys = {}
