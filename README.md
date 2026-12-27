# Kronos

Kronos is a daily routine assistant you can talk to or type to, with a 3D character that lights up as it speaks. Every AI model runs on the laptop, unless you turn on the optional cloud chat.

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

The character is a marble Greek god with a gold laurel wreath, standing on an arc reactor over a technical grid, with the voice set by `VOICE` in `backend/voice/voice.py`. His head comes from the statue scan "Mercury" by Joseph Nollekens (Usher Gallery, Lincoln), from [Three D Scans](https://threedscans.com). The 3D model is not in this repository: put your own `man.glb` in `avatar/people/` and run `npm run build` in `frontend`. It needs the same object, material and blend shape names as `avatar/avatar.glb`, which is shown when it is missing.

### The reactor lock

Kronos opens on the arc reactor, with a tesseract inside. Drag it a quarter turn to open the page. Set a secret code, a PIN, or both on that screen or in My routine. The code is three marks on the scale, 30 degrees apart, entered by letting go at each one. The PIN is four digits. Either one opens it. After five wrong tries, each further one has to wait 30 seconds. The keyboard works too: arrow keys turn it and Enter enters a mark.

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

Anything else is ordinary conversation. While you chat, the assistant notes things worth knowing later, such as an exam or a hobby. They are listed under "What I know about you" on the My routine page, where you can delete them or turn this off.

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

## The phone app (Android)

[android/](android/) is the same assistant as an app for Android 8 or newer, without the laptop. It listens for "Hey Kronos" in the background and brings the character up over whatever is open. Reminders arrive while it is closed. The wake word, the speech recognition and the routine all run on the phone.

It differs from the laptop in three ways:

- There is no 4B model. Fixed rules in [backend/brain/phone.py](backend/brain/phone.py) understand routine requests. If you turn cloud chat on and let it see your routine, Groq helps when the rules are unsure. Ordinary conversation needs cloud chat.
- It speaks with the phone's own voice, or with the Indian English voice from Sarvam if you add your key on the phone too.
- Its data is its own. Copy your routine over once with a file from `data/backups/`, on the phone's My routine page.

It also opens apps and does simple things on the phone: "open WhatsApp", "set an alarm for 6", "play lofi on YouTube", "call Mom". The rules are in [backend/skills/device.py](backend/skills/device.py) and [Device.kt](android/app/src/main/java/app/kronos/Device.kt) carries them out. It never calls or sends anything by itself: it fills in the number or the text and the user presses the button. Names are looked up on the phone, and only if the user allows contacts.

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
