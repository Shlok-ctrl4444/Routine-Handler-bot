"""Measure the avatar's frame rate in Chrome, alone and while the language model is answering.

    python benchmarks/avatar_fps.py models/Qwen3.5-4B-Q4_K_M.gguf gpu|cpu 60|30|paused [threads] [turns]
Opens one Chrome window with a temporary profile and closes it at the end.
"""
import json, subprocess, sys, tempfile, threading, time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import psutil
from llm import PROMPTS, RESULTS, ROOT, ask, server

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
model, device, cap = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
threads = int(sys.argv[4]) if len(sys.argv) > 4 else None
t0 = time.perf_counter()
turns, page_turns = len(sys.argv) > 5, []
if turns:
    from turn import spoken_turns
turns_done = threading.Event()
finished, stop, page, answers = threading.Event(), threading.Event(), {}, []


def answer_forever():
    i = 0
    if turns:
        page_turns.extend(spoken_turns(4))
        answers.append(ask(PROMPTS[3], max_tokens=50))
        turns_done.set()
        return
    while not stop.is_set():
        try:
            answers.append(ask(PROMPTS[i % len(PROMPTS)], max_tokens=50))
        except OSError:
            return  # the server was closed at the end of the test
        i += 1


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        print(f"{time.perf_counter() - t0:6.1f}s GET {self.path}", file=sys.stderr, flush=True)
        super().do_GET()

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        print(f"{time.perf_counter() - t0:6.1f}s {self.path} {body[:80].decode(errors='replace') if self.path == '/log' else ''}", file=sys.stderr, flush=True)
        if self.path == "/llm/start":
            threading.Thread(target=answer_forever, daemon=True).start()
        elif self.path == "/done":
            page.update(json.loads(body))
            finished.set()
        self.send_response(204)
        self.end_headers()


web = ThreadingHTTPServer(("127.0.0.1", 8766), partial(Handler, directory=str(ROOT)))
threading.Thread(target=web.serve_forever, daemon=True).start()
free_before = psutil.virtual_memory().available / 1024**3
with server(model, device, threads=threads), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
    ask(PROMPTS[0], max_tokens=20)  # warm up
    browser = subprocess.Popen([CHROME, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                                "--autoplay-policy=no-user-gesture-required", "--mute-audio", "--disable-features=CalculateNativeWinOcclusion", "--start-maximized",
                                "--new-window", "http://127.0.0.1:8766/benchmarks/fps.html?cap=" + cap])
    ok = finished.wait(100)
    if turns:
        turns_done.wait(90)
    free = psutil.virtual_memory().available / 1024**3
    stop.set()
    for child in psutil.Process(browser.pid).children(recursive=True) if browser.poll() is None else []:
        try: child.terminate()
        except psutil.NoSuchProcess: pass
    browser.terminate()
if not ok:
    sys.exit("The page did not finish in 100 seconds")
page["model"], page["model_device"] = model.name, device
if turns:
    page["spoken_turns"] = page_turns
page["threads"] = threads or "all 14"
page["free_ram_before_gb"] = round(free_before, 2)
page["free_ram_with_everything_open_gb"] = round(free, 2)
page["model_tokens_per_s_with_browser"] = [round(a["tokens_per_s"], 2) for a in answers if a["tokens_per_s"]]
RESULTS.mkdir(exist_ok=True)
(RESULTS / f"avatar-{model.stem}-{device}-{cap}-t{threads or 14}{'-turns' if turns else ''}.json").write_text(json.dumps(page, indent=2), encoding="utf-8")
print(json.dumps(page, indent=2))
