"""Compare processor thread counts for the 4B model, with a cool-down before each.

    python benchmarks/threads.py
"""
import json, time
import psutil
from llm import PROMPTS, RESULTS, ROOT, ask, server

out = []
for t in [4, 6, 8, 14]:
    time.sleep(30)
    with server(ROOT / "models/Qwen3.5-4B-Q4_K_M.gguf", "cpu", threads=t) as (proc, _):
        ask(PROMPTS[0], 10)
        cpu = psutil.Process(proc.pid)
        start, c0 = time.perf_counter(), sum(cpu.cpu_times()[:2])
        r = ask(PROMPTS[3], 100)
        out.append({"threads": t, "tokens_per_s": round(r["tokens_per_s"], 2),
                    "cores_busy": round((sum(cpu.cpu_times()[:2]) - c0) / (time.perf_counter() - start), 1),
                    "free_ram_gb": round(psutil.virtual_memory().available / 1024**3, 2)})
        print(out[-1], flush=True)
(RESULTS / "threads.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
