"""Time the voice (Kokoro) and speech recognition (Moonshine) on this machine.

    python benchmarks/speech.py
"""
import json, os, time
from pathlib import Path
import numpy as np, psutil, soundfile as sf
import onnxruntime as ort
from kokoro_onnx import Kokoro
from moonshine_voice import Transcriber, get_model_for_language

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"
SENTENCES = ["You have project work at two.",
             "Good morning! Your first study block starts at nine, so there is time for a short workout.",
             "If you finish the lab report by nine thirty, you can still wind down at ten thirty and be asleep by eleven."]
rss = lambda: psutil.Process(os.getpid()).memory_info().private / 1024**3
out = {"tts": [], "stt": []}
clips = []
for name in ["kokoro-v1.0.int8.onnx", "kokoro-v1.0.onnx"]:
    before = rss()
    t = time.perf_counter()
    k = Kokoro.from_session(ort.InferenceSession(str(ROOT / "models" / name), providers=["CPUExecutionProvider"]),
                            str(ROOT / "models/voices-v1.0.bin"))
    load = time.perf_counter() - t
    k.create("Warm up.", voice="af_heart")
    runs = []
    for s in SENTENCES:
        t = time.perf_counter()
        audio, sr = k.create(s, voice="af_heart")
        took = time.perf_counter() - t
        runs.append({"text": s, "synth_s": round(took, 2), "audio_s": round(len(audio) / sr, 2),
                     "x_realtime": round(len(audio) / sr / took, 2)})
        if name == "kokoro-v1.0.onnx":
            clips.append((s, audio, sr))
    out["tts"].append({"model": name, "load_s": round(load, 2), "memory_gb": round(rss() - before, 2), "runs": runs})
    del k

before = rss()
t = time.perf_counter()
path, arch = get_model_for_language("en")
stt = Transcriber(model_path=path, model_arch=arch)
load = time.perf_counter() - t
runs = []
for s, audio, sr in clips:
    n = int(len(audio) * 16000 / sr)
    pcm = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    t = time.perf_counter()
    tr = stt.transcribe_without_streaming(pcm.tolist(), 16000)
    took = time.perf_counter() - t
    runs.append({"spoken": s, "heard": " ".join(l.text for l in tr.lines), "audio_s": round(n / 16000, 2),
                 "transcribe_s": round(took, 2)})
out["stt"] = {"model": str(arch), "load_s": round(load, 2), "memory_gb": round(rss() - before, 2), "runs": runs,
              "note": "input was synthetic speech from Kokoro, not a person at a microphone"}
RESULTS.mkdir(exist_ok=True)
(RESULTS / "speech.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print(json.dumps(out, indent=2))
