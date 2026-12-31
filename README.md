# Kronos

Kronos is a daily routine assistant you can talk to or type to, with a 3D character that lights up as it speaks. Beside him is APPOLO, a second companion in the shape of a brain, who remembers what you tell him, and Dynamis, a gauntlet whose stones hold skills such as QUANT, for market research. Every AI model runs on the laptop, unless you turn on the optional cloud chat or connect one of QUANT's models.

**Status:** phases 1 (testing the laptop), 2 (text chat), 3 (the routine skill) and 5 (reminders and briefings) of 6 are done. The 3D character is on the page and a trial adds the voice. Phase 4, a faster voice, and phase 6, tuning the character, are left. It can also read your Google Calendar.

- [docs/plan.md](docs/plan.md): architecture, tech stack and the six phases
- [docs/phase-1-results.md](docs/phase-1-results.md): what was measured and what it decided
- [backend/](backend/) and [frontend/](frontend/): the app
- [android/](android/): the phone app
- [avatar/](avatar/): the 3D character, its controller, a demo page and the Blender source
- [benchmarks/](benchmarks/): the test scripts and raw results

![The character, idle and speaking](avatar/preview.png)

## Run the assistant (Windows)

Set up once:

1. With Python 3.11, run `py -3.11 -m venv .venv`, then `.venv\Scripts\pip install -r backend\requirements.txt`.
2. Unzip the [llama.cpp b13602 Windows Vulkan build](https://github.com/ggml-org/llama.cpp/releases/tag/b13602) into `tools/llama/`.
3. Put `Qwen3.5-4B-Q4_K_M.gguf` from [Unsloth's Hugging Face page](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) in `models/`. To try another model, set `ASSISTANT_MODEL` to its file, for example `models/Qwen3.5-2B-Q4_K_M.gguf`, and check it with the tests below.

Then double-click `Start-Assistant.cmd`. The first start also builds the page, which needs Node. The chat opens at http://127.0.0.1:8780, and closing the window stops it. Chats are saved in `data/assistant.db` on this computer only.

### Trial with voice

`Start-Trial.cmd` starts the same app with speech turned on, at http://127.0.0.1:8770. Hold the button to talk, or type; answers are spoken and the character moves with them. It shares the saved chats. Close `Start-Assistant.cmd` first, because running both uses a lot of memory.

It needs two more steps: `.venv\Scripts\pip install -r backend\requirements-voice.txt`, and `kokoro-v1.0.onnx` and `voices-v1.0.bin` from the [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) in `models/`. The speech recognition model downloads itself on the first start.

### The character

The character is a marble Greek god with a gold laurel wreath, floating in a sphere of cyan and gold points on a black page, with the voice set by `VOICE` in `backend/voice/voice.py`. His head comes from the statue scan "Mercury" by Joseph Nollekens (Usher Gallery, Lincoln), from [Three D Scans](https://threedscans.com). The 3D model is not in this repository: put your own `man.glb` in `avatar/people/` and run `npm run build` in `frontend`. It needs the same object, material and blend shape names as `avatar/avatar.glb`, which is shown when it is missing.

### The reactor lock

Kronos opens on the arc reactor, with a tesseract inside. Drag it a quarter turn to open the page. Set a secret code, a PIN, or both on that screen or in My routine. The code is one mark on the scale, entered by turning to it and letting go. There are 11 to choose from, so the PIN, four digits, keeps people out better. Either one opens it. A code of three marks from an older version is asked for once more, and then its first mark is the code. After five wrong tries, each further one has to wait 30 seconds. The keyboard works too: arrow keys turn it and Enter enters a mark.

On the phone, the fingerprint or screen lock of the phone itself also opens it, in case you forget. The phone app locks again when it was out of sight for a minute. "Hey Kronos" still answers without the code or PIN.

The lock keeps people out of the page. It does not encrypt the saved chats, and someone who can use this computer's files or the browser's developer tools can get past it. On the laptop, clearing the browser's site data for 127.0.0.1 removes a forgotten code or PIN. Reminders are still spoken while it is locked.

## What you can say

Describe a usual day with times to set up your routine, then check the table and save it. After that:

- "What's my day look like?", "What's next?", "Am I free at 4?", "When is gym?"
- "Remind me to call home at 7", "I need to buy milk tomorrow", "I finished my workout"
- "Move lunch to 1:30", "Add piano every Monday at 5 pm", "How was my week?"
- "Remember I don't take calls before 10"
- "Give me a study plan for tomorrow", then "Add all of this to tomorrow". It lists the steps it found and waits for your yes.
- Follow-ups: "Add it on Tuesday too", "Push it back an hour", "Same time as gym", "Skip it on Fridays", "Remove the other one"
- "Remind me to take my vitamins every day at 9 pm", "Remind me about gym"

Anything else is ordinary conversation. What you tell him to remember goes to APPOLO, and Kronos keeps no notes about you himself. What he noted in earlier versions stays under "What I know about you" on the My routine page, where you can delete it.

**Cloud chat (optional, off by default):** a much larger model at [Groq](https://console.groq.com/docs/models) can answer ordinary conversation. Paste a free Groq key on the My routine page, then turn the switch on. Groq requires users to be 18 or older.

- Routine questions and changes are always handled on this computer. Which kind a message is gets decided here first.
- Groq gets the messages that are left, and its own earlier answers. It sees your routine, tasks, calendar and saved facts only if you tick the second box.
- When Groq's free limit is reached or the internet is down, the local model answers. Answers from Groq are marked in the chat.
- The key is kept in Windows Credential Manager, not in the database or its backups.
- The provider's address and model are at the top of [backend/brain/cloud.py](backend/brain/cloud.py).

**Indian English voice (optional, off by default):** Kronos can speak with a male voice from [Sarvam](https://docs.sarvam.ai/api/getting-started/models/bulbul). Paste a Sarvam key on the My routine page, in the trial. New accounts get ₹100 of free credit, and the voice costs ₹20 for 10,000 characters after that (checked on 23 December 2026).

- Everything Kronos says aloud is sent to Sarvam while it is on, including your routine and reminders. What you say is not. Sarvam keeps it for good unless you choose No retention in its [Data policy](https://docs.sarvam.ai/api/platform/data-retention).
- Without a key, internet or credit, the usual voice speaks.
- The key is kept in Windows Credential Manager. The address, model and voices are at the top of [backend/voice/sarvam.py](backend/voice/sarvam.py).

**Google Calendar (optional):** paste your calendar's "Secret address in iCal format" on the My routine page. Your events then appear in your day, free time, reminders and briefings. The assistant reads the calendar every 10 minutes and never changes it. The address works like a password, so it is kept only in the local database (unencrypted) and sent only to Google. Recent changes can take a while to show, because Google decides when the address updates.

Reminders, a morning briefing and an evening check-in are spoken in the trial and shown in the chat. Turn them on, and allow pop-up notifications, on the My routine page. They work while the assistant is running and its page is open. A one-time reminder missed while it was closed is given when you open it again; a routine activity is only announced up to 15 minutes late.

The model sees what is saved and the last few messages, and only picks the action and the item. Python in [backend/skills/routine/](backend/skills/routine/) works out the days and times, and writes the answer. Changes to the routine wait for your yes, and the My routine page shows everything saved.

## APPOLO, the memory companion

Kronos looks after your day, and APPOLO looks after what you want to remember. Choose one with the names KRONOS and APOLLO at the top of the page, or start with "Appolo, ...". He has a voice, a conversation and a database of his own.

- "Remember that I parked on level 3", "Don't let me forget that Priya is allergic to peanuts"
- "Where did I park?", "What do you know about Priya?", "What did I do last week?"
- "My exam moved to the 14th": he shows what he has and asks before changing it. Older versions are kept.
- "Forget that", "Undo that". The Memories tab shows everything he keeps, where you can correct, delete or bring back each one.

A memory is made in two steps:

1. **Reading.** Fixed rules take simple sentences. Others go to the local 4B model, or to Groq if you allow it. The reader only fills in a form: what it is about, what kind of memory it is, the date as it was said, and how sure it is.
2. **Checking.** Python in [backend/appolo/](backend/appolo/) compares the form with your sentence. A form that lost a "not", a number, a date or a name is refused. Python also works out the dates, finds duplicates and conflicts, and is the only part that writes to the database. When something is unclear he asks you.

**Through Kronos.** Say or type "save in Appolo that my locker number is 214", "remember that ...", or "save that in Appolo" about what you just said, and Kronos passes it on. "Ask Appolo where I parked" works too, and Kronos looks in APPOLO's memories when a question seems to be about one. Routine, tasks and reminders stay with Kronos, so "remind me to ..." is still a task. These exchanges are left out of what Kronos sends to his cloud chat.

He keeps things you ask him to remember. Something you only mention is offered, not saved. When he finds nothing, he says so.

**Groq for APPOLO (optional, off by default)** has its own switch on the Memories tab and uses the same Groq key as Kronos. Groq gets only the sentence to be read, never your stored memories. Without it, or when it fails, the reading stays on this computer.

**The database** on the laptop is PostgreSQL 18. It comes as a Python package, runs only while the assistant runs, and listens only on this computer. The files are in `data/appolo-db`, and its password is made on the first start and kept in Windows Credential Manager. If the packages at the end of `backend/requirements.txt` are not installed, he uses the file `data/appolo.db`. The phone always uses such a file. The phone and the laptop don't share memories.

A copy is saved each day in `data/backups/appolo-<date>.json`, and the newest 7 are kept. Close the assistant before the last two:

- `.venv\Scripts\python -m backend.appolo.manage check`
- `.venv\Scripts\python -m backend.appolo.manage backup`
- `.venv\Scripts\python -m backend.appolo.manage restore data\backups\<file>`
- `.venv\Scripts\python -m backend.appolo.manage move` takes memories from the file to PostgreSQL

The brain is made from published averages of human anatomy by [avatar/source/make_brain.py](avatar/source/make_brain.py). Its sources and licences are in [avatar/brain-LICENSE.txt](avatar/brain-LICENSE.txt).

## Dynamis, the gauntlet

The Dynamis tab shows a gauntlet beside the companion, with one stone on each finger. Tap a stone to wake it. The index finger holds **QUANT**. The other four are empty and say so.

Which stone holds which skill is one table in [backend/skills/registry.py](backend/skills/registry.py), and how the stones look is in [frontend/src/dynamis/gems.ts](frontend/src/dynamis/gems.ts). To add a skill:

1. Write a class with `open`, `ask`, `rest` and `close`, as in [backend/skills/framework.py](backend/skills/framework.py), in a folder of its own under `backend/skills/`.
2. Fill in one `Gem` line with its name, the class, where it runs and what it may use: a data folder, stored keys, or the internet. It gets nothing it doesn't list.
3. Add its page to [frontend/src/skills/pages.ts](frontend/src/skills/pages.ts).

A skill's code is loaded when its stone is first opened. The hand is made by [avatar/source/make_dynamis.py](avatar/source/make_dynamis.py).

### QUANT

QUANT is a research tool for market data: prices, charts, indicators, statistics, options, strategies with backtests, portfolios and risk. It runs on the laptop and in the phone app. On the laptop, set it up once with `.venv\Scripts\pip install -r backend\requirements-quant.txt`.

- **Numbers come from Python, never from a model.** A model only chooses which tool to run and explains its result. Each result says whether it is observed, estimated, simulated or hypothetical, and lists its data and assumptions.
- **Prices** come from Yahoo Finance (unofficial, for personal use), from Upstox with your own access token, or from a CSV file. A failed provider is reported, never replaced by another.
- **Backtests** trade at the next bar's open, include costs, and hold back the last 30% of the period. Rules can't see future prices. Past results don't promise future ones.
- **Experiments** are saved with their settings, package versions and a fingerprint of the data, and can be run again.
- **Models are optional.** The forms work without one, and so do simple requests such as "Plot RELIANCE with RSI and EMA 50". For other questions, connect GLM-4.7 Flash on Cloudflare Workers AI, Gemini 3.8 Flash, or both, in QUANT's Settings. Neither stands in for the other. With a free Gemini key, Google may use what is sent to improve its products.
- **Privacy.** A model gets your question, QUANT's own conversation and the main numbers of its results. Kronos's chats and APPOLO's memories are never sent. Keys are kept in Windows Credential Manager, or in Android's key store on the phone.
- **Memory.** On the laptop it works in a process of its own, which starts when you open QUANT and ends five minutes after you leave.

Its data on the laptop is in `data/quant`, apart from Kronos's and APPOLO's: prices as Parquet files read with DuckDB, and experiments in SQLite. The daily backups don't include it.

**On the phone** the same Python code runs inside the app, without the laptop. Android has no SciPy for apps, so it uses [Pyodide](https://pyodide.org), which is Python and its packages compiled for the browser that Android has built in. [android/prepare.py](android/prepare.py) downloads it from its GitHub releases when the app is built. These things differ:

- It takes several seconds to open, and it gives its memory back a minute after you leave.
- Android System WebView has to be up to date.
- Live option quotes only work on the laptop. Prices, Greeks and implied volatility from your own numbers work on both.
- Models that are fitted by trial, such as GARCH and the calm and wild periods, can differ from the laptop in the third or fourth digit. The other tools give the same numbers.
- Prices are read directly from the address behind Yahoo's charts instead of with yfinance, and saved in NumPy's files instead of Parquet.
- Its prices, experiments and keys are its own. They aren't shared with the laptop.

## The phone app (Android)

[android/](android/) is the same assistant as an app for Android 8 or newer, without the laptop. It listens for "Hey Kronos" and "Hey Appolo" in the background and brings up the one you called over whatever is open. Reminders arrive while it is closed. The wake word, the speech recognition and the routine all run on the phone.

It differs from the laptop in four ways:

- There is no 4B model. Fixed rules in [backend/brain/phone.py](backend/brain/phone.py) understand routine requests. If you turn cloud chat on and let it see your routine, Groq helps when the rules are unsure. Ordinary conversation needs cloud chat.
- It speaks with the phone's own voice, or with the Indian English voice from Sarvam if you add your key on the phone too.
- Its data is its own. Copy your routine over once with a file from `data/backups/`, on the phone's My routine page.
- QUANT runs in it too, with the few differences listed [above](#quant).

It also opens apps and does simple things on the phone: "open WhatsApp", "set an alarm for 6", "play lofi on YouTube", "call Mom". The rules are in [backend/skills/device.py](backend/skills/device.py) and [Device.kt](android/app/src/main/java/app/kronos/Device.kt) carries them out. It never calls or sends anything by itself: it fills in the number or the text and the user presses the button. Names are looked up on the phone, and only if the user allows contacts.

One small model listens for both names, so the second one costs hardly any extra battery. Each can be turned off, and each can be taught your own way of saying it, on the My routine page. A phrase that sounds almost the same, such as "Hey Apollonia" or "Hey, a pillow", also calls APPOLO. The names are not listened for while the companions speak or while another app, such as a call, holds the microphone.

After the phone restarts, Android only lets it listen again once you tap its notification.

To build it you need JDK 17, the Android SDK (platform 36), Gradle 8.14 and Python 3.13:

```
npm run build --prefix frontend
python android/prepare.py
cd android
gradle assembleRelease
```

`prepare.py` downloads the speech models. The app includes `avatar/people/man.glb` if it is there, so don't publish that build. A release build needs `android/signing.properties` with `file`, `password` and `alias`. Keep that key: Android only installs an update signed with the same one. Run `prepare.py` again after changing the page or the backend.

## Your saved data

Everything is in one SQLite file, `data/assistant.db`, on this computer only. The first start each day checks it and copies it to `data/backups/`, and the newest 7 daily copies are kept. The copies hold everything too, including the calendar address, so keep them private. To protect against a broken disk, copy the folder to another drive now and then.

- Check it: `.venv\Scripts\python -m backend.memory.database check`
- Back it up now: `.venv\Scripts\python -m backend.memory.database backup`
- Go back to a copy (close the assistant first): `.venv\Scripts\python -m backend.memory.database restore data\backups\<file>`

Don't copy `assistant.db` by hand while the assistant is running, because the newest changes may still be in the `-wal` file beside it. `.venv\Scripts\python -m benchmarks.database` times the database on made-up data.

## Tests

To check the real model on 210 sample messages, run `.venv\Scripts\python -m backend.tests.eval_routine`, then again with `--fresh` with `--context`, which tests whole conversations, and with `--chat`, which tests everyday chat.

Run the other tests with `.venv\Scripts\python -m pytest backend`. To work on the page, run the assistant and then `npm run dev` in `frontend`.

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
