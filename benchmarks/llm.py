"""Time a local language model through llama.cpp's server, the way the app will use it.

    python benchmarks/llm.py models/Qwen3.5-4B-Q4_K_M.gguf [--device cpu]
"""
import argparse, json, subprocess, time, urllib.request
from contextlib import contextmanager
from pathlib import Path
import psutil

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"
PORT = 8765
SYSTEM = ("You are a friendly daily routine assistant. Keep answers short and spoken in style. "
          "Today is Tuesday. The user's routine: 07:00 wake up, 07:30 gym, 09:00 study block, "
          "13:00 lunch, 14:00 project work, 18:00 walk, 20:00 dinner, 22:30 wind down, 23:00 sleep. "
          "Open tasks: finish the lab report, call the bank, buy groceries.")
PROMPTS = ["What should I do after lunch today?",
           "I woke up at nine. Rearrange my morning so I still get a workout in.",
           "Give me a short motivational good-morning message and list my open tasks.",
           "Plan my evening so that I finish the lab report and still sleep on time."]


@contextmanager
def server(model, device="gpu", ctx=4096, threads=None):
    args = [str(ROOT / "tools/llama/llama-server.exe"), "-m", str(model), "-c", str(ctx), "-np", "1",
            "--host", "127.0.0.1", "--port", str(PORT), "--reasoning-budget", "0", "--jinja"]
    args += ["-ngl", "0", "--device", "none"] if device == "cpu" else ["-ngl", "99"]
    if threads:
        args += ["-t", str(threads)]
    log = open(ROOT / "benchmarks" / "server.log", "w")
    start = time.perf_counter()
    proc = subprocess.Popen(args, stdout=log, stderr=log)
    try:
        while True:
            if proc.poll() is not None:
                raise RuntimeError("llama-server stopped early; see benchmarks/server.log")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2).read()
                break
            except OSError:
                time.sleep(0.25)
        yield proc, time.perf_counter() - start
    finally:
        proc.terminate()
        proc.wait(20)
        log.close()


def first_sentence(prompt):
    """Return as soon as the first sentence is complete, as the app will do before speaking."""
    return ask(prompt, stop_after_sentence=True)["text"].strip()


def ask(prompt, max_tokens=160, stop_after_sentence=False):
    body = json.dumps({"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                       "max_tokens": max_tokens, "temperature": 0.7, "stream": True,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", body,
                                 {"Content-Type": "application/json"})
    start, first, sentence, text, timings = time.perf_counter(), None, None, "", {}
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            if not line.startswith(b"data: ") or b"[DONE]" in line:
                continue
            d = json.loads(line[6:])
            timings = d.get("timings") or timings
            piece = (d["choices"][0]["delta"].get("content") or "") if d.get("choices") else ""
            if piece:
                text += piece
                first = first or time.perf_counter() - start
                if sentence is None and any(c in piece for c in ".!?"):
                    sentence = time.perf_counter() - start
                    if stop_after_sentence:
                        break
    return {"prompt": prompt, "first_token_s": first, "first_sentence_s": sentence,
            "tokens": timings.get("predicted_n"), "tokens_per_s": timings.get("predicted_per_second"),
            "prompt_tokens": timings.get("prompt_n"), "prompt_tokens_per_s": timings.get("prompt_per_second"),
            "text": text}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("--device", choices=["gpu", "cpu"], default="gpu")
    a = p.parse_args()
    gb = lambda n: round(n / 1024**3, 2)
    before = psutil.virtual_memory().available
    with server(a.model, a.device) as (proc, load_s):
        runs = [ask(q) for q in PROMPTS]
        mem = psutil.Process(proc.pid).memory_info()
        out = {"model": a.model.name, "device": a.device, "load_s": round(load_s, 1),
               "free_ram_before_gb": gb(before), "free_ram_during_gb": gb(psutil.virtual_memory().available),
               "server_private_gb": gb(mem.private), "server_working_set_gb": gb(mem.rss), "runs": runs}
    out["mean_tokens_per_s"] = round(sum(r["tokens_per_s"] for r in runs) / len(runs), 2)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"llm-{a.model.stem}-{a.device}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2))
