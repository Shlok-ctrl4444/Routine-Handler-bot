"""Trial run: the phase 1 parts joined into one page. Not the real app (no saved memory, tools or reminders).

    .venv\\Scripts\\python trial\\server.py [--no-browser]
Serves only this computer, at http://127.0.0.1:8770. Stops after 30 idle minutes, or with Ctrl+C.
"""
import base64, json, queue, re, sys, threading, time, urllib.request, webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))
import numpy as np, onnxruntime as ort
from kokoro_onnx import Kokoro
from moonshine_voice import Transcriber, get_model_for_language
from llm import PORT, server

WEB = 8770
IDLE_LIMIT = 30 * 60
opts = ort.SessionOptions()
opts.intra_op_num_threads = 4
print("Loading the voice and speech recognition...", flush=True)
kokoro = Kokoro.from_session(ort.InferenceSession(str(ROOT / "models/kokoro-v1.0.onnx"), opts,
                             providers=["CPUExecutionProvider"]), str(ROOT / "models/voices-v1.0.bin"))
kokoro.create("Ready.", voice="af_heart")
path, arch = get_model_for_language("en")
stt = Transcriber(model_path=path, model_arch=arch)
busy = threading.Lock()
last_used = time.time()


def system_prompt(routine):
    now = time.strftime("%A %d %B %Y, %H:%M")
    return ("You are a friendly daily routine assistant. Your words are spoken aloud, so answer in one to three short "
            "sentences of plain text, without lists, markdown or emoji. Only use times and tasks the user gave you. "
            "You can only talk about their routine and plan their day. You have no internet, weather or maps, and in this "
            "trial you cannot save anything or set reminders; say so if asked. "
            + (f"The user's routine and tasks:\n{routine}" if routine else "The user has not entered a routine yet.")
            + f"\nIt is now {now}.")


def model_words(messages, stop):
    body = json.dumps({"messages": messages, "max_tokens": 200, "temperature": 0.5, "stream": True,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        for line in r:
            if stop.is_set():
                return
            if line.startswith(b"data: ") and b"[DONE]" not in line:
                choices = json.loads(line[6:]).get("choices")
                word = choices and choices[0]["delta"].get("content")
                if word:
                    yield word


def speakable(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.,!?;:'’%&/-]", "", text)).strip()


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.split("?")[0].startswith(("/trial/", "/avatar/")) and ".." not in self.path:
            return super().do_GET()
        self.send_error(404)

    def send(self, **event):
        with self.write_lock:
            self.wfile.write(json.dumps(event).encode() + b"\n")
            self.wfile.flush()

    def do_POST(self):
        global last_used
        # Only this page may ask: other websites open in the browser are refused.
        if self.path != "/ask" or self.headers.get("Origin") not in (f"http://localhost:{WEB}", f"http://127.0.0.1:{WEB}"):
            return self.send_error(403)
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.write_lock = threading.Lock()
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        self.close_connection = True
        last_used = time.time()
        stop = threading.Event()
        with busy:
            try:
                self.answer(ask, stop)
            except OSError:
                pass  # the page pressed Stop or closed
            except Exception as e:
                print("Error:", repr(e), flush=True)
                try: self.send(error="Something went wrong. Please try again.")
                except OSError: pass
            finally:
                stop.set()

    def answer(self, ask, stop):
        start = time.perf_counter()
        text = (ask.get("text") or "").strip()
        if ask.get("audio"):
            pcm = np.frombuffer(base64.b64decode(ask["audio"]), dtype="<i2").astype(np.float32) / 32768
            text = " ".join(l.text for l in stt.transcribe_without_streaming(pcm.tolist(), 16000).lines).strip()
            self.send(heard=text)
        if not text:
            return self.send(error="I didn't catch any words. Hold the button while you speak.")
        jobs, first = queue.Queue(), []

        def voice():
            while (sentence := jobs.get()) is not None:
                if stop.is_set():
                    continue
                try:
                    audio, _ = kokoro.create(sentence, voice="af_heart")
                    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
                    self.send(audio=base64.b64encode(pcm).decode())
                    first.append(time.perf_counter() - start)
                except Exception:
                    stop.set()

        talker = threading.Thread(target=voice, daemon=True)
        talker.start()
        messages = [{"role": "system", "content": system_prompt((ask.get("routine") or "")[:3000])}]
        messages += [m for m in ask.get("history", [])[-6:] if m.get("role") in ("user", "assistant")]
        messages.append({"role": "user", "content": text[:1000]})
        pending, count, spoken, began = "", 0, False, time.perf_counter()
        try:
            for word in model_words(messages, stop):
                self.send(token=word)
                pending, count = pending + word, count + 1
                # Start speaking at the first comma, so the first sound comes sooner.
                while m := re.search(r"[.!?]+\s|\n" if spoken else r"[.!?]+\s|\n|(?<=.{12}),\s", pending):
                    if s := speakable(pending[:m.end()]):
                        jobs.put(s)
                        spoken = True
                    pending = pending[m.end():]
            if s := speakable(pending):
                jobs.put(s)
        finally:
            jobs.put(None)
            took = time.perf_counter() - began
            talker.join()
        self.send(done=True, first_sound_s=round(first[0], 1) if first else None, words_s=round(count / took, 1))


def stop_when_idle(web):
    while time.time() - last_used < IDLE_LIMIT:
        time.sleep(20)
    print("Idle for 30 minutes, stopping.", flush=True)
    web.shutdown()


if __name__ == "__main__":
    print("Loading the language model...", flush=True)
    with server(ROOT / "models/Qwen3.5-2B-Q4_K_M.gguf", "cpu", threads=4):
        web = ThreadingHTTPServer(("127.0.0.1", WEB), partial(Handler, directory=str(ROOT)))
        web.daemon_threads = True
        threading.Thread(target=stop_when_idle, args=(web,), daemon=True).start()
        url = f"http://127.0.0.1:{WEB}/trial/"
        print(f"Ready: {url}\nPress Ctrl+C here to stop.", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        try:
            web.serve_forever()
        except KeyboardInterrupt:
            pass
