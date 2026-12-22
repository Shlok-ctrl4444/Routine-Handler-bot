"""Speech in and out, on this computer: Moonshine listens and Kokoro speaks."""
import re
import threading

SPEAKING_RATE = 24000  # samples per second sent to the page
HEARING_RATE = 16000  # samples per second expected from the page
MAX_SECONDS = 60
VOICE = {"am_fenrir": 0.6, "am_michael": 0.4}  # a blend of Kokoro's voices; more am_michael sounds older


class Sentences:
    """Cuts streamed text into pieces to speak. The first cut may be at a comma, so the first sound comes sooner."""

    def __init__(self):
        self.pending, self.started = "", False

    def add(self, text: str) -> list[str]:
        self.pending += text
        ready = []
        while cut := re.search(r"[.!?]+\s|\n" if self.started else r"[.!?]+\s|\n|(?<=.{12}),\s", self.pending):
            ready += self._clean(self.pending[:cut.end()])
            self.pending = self.pending[cut.end():]
        return ready

    def rest(self) -> list[str]:
        text, self.pending = self.pending, ""
        return self._clean(text)

    def _clean(self, text: str) -> list[str]:
        text = re.sub(r"\s+", " ", re.sub(r"[^\w\s.,!?;:'’%&/-]", "", text)).strip()
        if not re.search(r"\w", text):
            return []
        self.started = True
        return [text]


class LocalVoice:
    def __init__(self, models):
        self.models = models
        self.speaking, self.hearing = threading.Lock(), threading.Lock()

    def load(self):
        # Imported here because the text-only app does not need these packages.
        import onnxruntime as ort
        from kokoro_onnx import Kokoro
        from moonshine_voice import Transcriber, get_model_for_language

        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        session = ort.InferenceSession(str(self.models / "kokoro-v1.0.onnx"), options, providers=["CPUExecutionProvider"])
        # Gives working memory back after each sentence: about 200 MB less, at the same speed.
        give_back, run = ort.RunOptions(), session.run
        give_back.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        session.run = lambda names, inputs, options=None: run(names, inputs, options or give_back)
        self.kokoro = Kokoro.from_session(session, str(self.models / "voices-v1.0.bin"))
        self.style = sum(share * self.kokoro.get_voice_style(name) for name, share in VOICE.items())
        self.speak("Ready.")  # the first run is slow, so do it before the user waits for it
        path, arch = get_model_for_language("en")
        self.moonshine = Transcriber(model_path=path, model_arch=arch)

    def speak(self, text: str) -> bytes:
        """Returns 16-bit mono sound at SPEAKING_RATE."""
        import numpy as np
        with self.speaking:
            audio, _ = self.kokoro.create(text, voice=self.style)
        return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()

    def hear(self, sound: bytes) -> str:
        """Takes 16-bit mono sound at HEARING_RATE."""
        import numpy as np
        samples = np.frombuffer(sound[:len(sound) // 2 * 2], dtype="<i2").astype(np.float32) / 32768
        with self.hearing:
            lines = self.moonshine.transcribe_without_streaming(samples.tolist(), HEARING_RATE).lines
        return " ".join(line.text for line in lines).strip()
