"""Gathers what the Android app needs from outside this folder. Run it before Gradle, and again after changing the page or the backend.

    npm run build --prefix frontend
    python android/prepare.py
"""
import shutil
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, APP, CACHE = HERE.parent, HERE / "app", HERE / "build" / "downloads"
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
WAKE = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
HEAR = "sherpa-onnx-moonshine-base-en-quantized-2026-02-27"
MODELS = {  # what to keep, and its name in the app
    f"kws-models/{WAKE}.tar.bz2": {"tokens.txt": "wake/tokens.txt", "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx": "wake/encoder.onnx",
                                   "decoder-epoch-12-avg-2-chunk-16-left-64.onnx": "wake/decoder.onnx",
                                   "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx": "wake/joiner.onnx"},
    f"asr-models/{HEAR}.tar.bz2": {"tokens.txt": "hear/tokens.txt", "encoder_model.ort": "hear/encoder.ort", "decoder_model_merged.ort": "hear/decoder.ort",
                                   "LICENSE": "hear/LICENSE"},
}


def download(name: str) -> Path:
    target = CACHE / Path(name).name
    if not target.exists():
        print("Downloading", target.name)
        CACHE.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        urllib.request.urlretrieve(f"{RELEASES}/{name}", part)
        part.rename(target)
    return target


def ways_to_say_it() -> str:
    """How the small wake model spells "Hey Kronos" and "Hey Appolo" when different voices say them. It doesn't know the names, so one spelling misses most of them.
    Found by letting it write down generated voices; 0.25 is how sure it must be. The word after @ says which of the two was called.
    "He chronic...", "he pillow..." and the like are left out, because people say that."""
    hey = ["▁HE Y", "▁HA Y", "▁HE", "▁PA Y", "▁WHO", "▁HIGH"]
    name = ["▁K RO N", "▁C RO N", "▁ CH RO N"]
    end = ["O S", "US", "OUS", "IS", "IC E", "A S"]
    ways = [f"{h} {n} {e} :1.0 #0.25 @kronos" for h in hey for n in name for e in end if not (h == "▁HE" and e == "IC E")]
    hey = ["▁HE Y", "▁HA Y", "▁HA Y S", "▁HA Y ' S", "▁PA Y", "▁TA Y"]
    name = ["A ▁BE LO W", "▁A ▁BE LO W", "▁UP ▁BE LO W", "▁A ▁BE LO VE", "▁A ▁BA LO", "▁A ▁BA LL O", "▁A ▁PO LL O", "▁A PO LO", "A PO LO", "▁A PO LO VE", "▁A PO LL O", "A PO LL O",
            "▁A ▁PA LO", "▁A ▁PA LL O", "▁A ▁P E LO", "A ▁P E LO", "▁E P IL O", "▁APP AL LO W", "▁APP AL LO", "▁APP E AL O", "▁APP LE LO",
            "▁UP LO W", "▁UP ▁A LO", "▁UP ▁A LO W", "▁UP ▁A LO NG", "▁UP ▁HE LL O", "E P LO W", "E P ▁A LO W", "E P ▁A LO NG", "E P ▁HE LL O", "▁A LO W"]
    ways += [f"{h} {n} :1.0 #0.25 @appolo" for h in hey for n in name]
    ways += ["▁HE Y ▁BE LO W :1.0 #0.25 @appolo"]
    ways += [f"▁HE {n} :1.0 #0.25 @appolo" for n in ("▁A ▁BE LO W", "▁E P IL O", "▁A PO LO", "▁A PO LL O", "▁A ▁PA LL O", "▁A ▁P E LO", "▁A B O LU", "▁APP AL LO W", "▁APP E LL OW")]
    return "\n".join(ways) + "\n"


def main():
    page = ROOT / "frontend" / "dist"
    if not page.exists():
        raise SystemExit("Build the page first: npm run build --prefix frontend")
    prepared = APP / "prepared"
    shutil.rmtree(prepared, ignore_errors=True)
    assets, python = prepared / "assets", prepared / "python"
    shutil.copytree(page, assets / "page", ignore=shutil.ignore_patterns("Quant-*", "plotly*"))  # QUANT runs on the laptop
    for hand in (assets / "page/assets").glob("dynamis-*.glb"):  # the phone shows the lighter one
        if not hand.name.startswith("dynamis-small"):
            hand.unlink()
    if people := list((assets / "page/assets").glob("man-*.glb")):  # the first character is only used when he is missing
        for unused in (assets / "page/assets").glob("avatar-*.glb"):
            unused.unlink()
    shutil.copytree(ROOT / "backend", python / "backend", ignore=shutil.ignore_patterns("tests", "__pycache__", "main.py", "postgres.py", "manage.py", "*.txt", "quant"))
    for archive, files in MODELS.items():
        with tarfile.open(download(archive)) as tar:
            for source, name in files.items():
                (assets / name).parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(f"{Path(archive).name.removesuffix('.tar.bz2')}/{source}") as inside, open(assets / name, "wb") as out:
                    shutil.copyfileobj(inside, out)
    shutil.copy(download("asr-models/silero_vad.onnx"), assets / "wake/voice.onnx")
    (assets / "wake/keywords.txt").write_text(ways_to_say_it(), encoding="utf-8")
    (APP / "libs").mkdir(exist_ok=True)
    shutil.copy(download("v2.0.4/sherpa-onnx-static-link-onnxruntime-2.0.4.aar"), APP / "libs/sherpa-onnx.aar")
    print("Ready. The character is", "yours." if people else "the first one, because avatar/people/man.glb is missing.")


if __name__ == "__main__":
    main()
