# Routine Handler Bot

A daily routine assistant you can talk to or type to, with a 3D character that lights up as it speaks. Every AI model runs on the laptop, with no cloud model.

**Status:** phase 1 of 6 (testing the laptop) is done. The app itself is not built yet; phase 2 is text chat.

- [docs/plan.md](docs/plan.md): architecture, tech stack and the six phases
- [docs/phase-1-results.md](docs/phase-1-results.md): what was measured and what it decided
- [avatar/](avatar/): the 3D character, its controller, a demo page and the Blender source
- [benchmarks/](benchmarks/): the test scripts and raw results

![The character, idle and speaking](avatar/preview.png)

## See the character

```
python -m http.server 8000 --directory avatar
```

Open http://localhost:8000 and press "Play sample voice". The page loads three.js from a CDN, so it needs an internet connection.

## Repeat the measurements (Windows)

1. Create the environment with Python 3.11: `py -3.11 -m venv .venv`, then `.venv\Scripts\pip install -r benchmarks\requirements.txt`.
2. Unzip the [llama.cpp b13602 Windows Vulkan build](https://github.com/ggml-org/llama.cpp/releases/tag/b13602) into `tools/llama/`.
3. Put these in `models/`: `Qwen3.5-2B-Q4_K_M.gguf` and `Qwen3.5-4B-Q4_K_M.gguf` from Unsloth's Hugging Face pages, and `kokoro-v1.0.onnx`, `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the [kokoro-onnx model files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1).
4. Run the main test: `.venv\Scripts\python benchmarks\avatar_fps.py models\Qwen3.5-2B-Q4_K_M.gguf cpu 30 4 turns`. It opens a Chrome window and closes it when finished.

Downloaded models, tools and `.env` files are git-ignored.
