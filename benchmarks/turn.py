"""One spoken turn: recognise a question, get the first sentence, and voice it. Used by avatar_fps.py."""
import time
import numpy as np, onnxruntime as ort
from kokoro_onnx import Kokoro
from moonshine_voice import Transcriber, get_model_for_language
from llm import PROMPTS, ROOT, first_sentence

opts = ort.SessionOptions()
opts.intra_op_num_threads = 4
kokoro = Kokoro.from_session(ort.InferenceSession(str(ROOT / "models/kokoro-v1.0.onnx"), opts,
                             providers=["CPUExecutionProvider"]), str(ROOT / "models/voices-v1.0.bin"))
path, arch = get_model_for_language("en")
stt = Transcriber(model_path=path, model_arch=arch)
questions = []
for q in PROMPTS:
    a, sr = kokoro.create(q, voice="am_michael")
    n = int(len(a) * 16000 / sr)
    questions.append(np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32).tolist())


def spoken_turns(count):
    out = []
    for pcm in questions[:count]:
        t0 = time.perf_counter()
        heard = " ".join(l.text for l in stt.transcribe_without_streaming(pcm, 16000).lines)
        t1 = time.perf_counter()
        sentence = first_sentence(heard)
        t2 = time.perf_counter()
        kokoro.create(sentence, voice="af_heart")
        t3 = time.perf_counter()
        out.append({"heard": heard, "first_sentence": sentence, "recognise_s": round(t1 - t0, 2),
                    "model_s": round(t2 - t1, 2), "voice_s": round(t3 - t2, 2), "first_sound_s": round(t3 - t0, 2)})
    return out
