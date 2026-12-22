# Voice assistant with a 3D avatar: architecture and build plan

22 December 2026

## Summary

Version 1 is a daily routine assistant you can talk to or type to, with a 3D character that lights up as it speaks. Every AI model runs on this laptop, with no cloud model and no usage fees. Quant comes later as an add-on skill.

The best hardware upgrade is a second 16 GB memory stick. Memory is the tightest limit here, for both capacity and speed.

**Phase 1 is done.** The laptop can run the assistant with Qwen3.5 2B on the processor and the character at 30 fps. The first spoken word is still too slow, at 3 to 8 seconds, so phase 4 has to fix that.

| Part | Found on this laptop | What it means |
| --- | --- | --- |
| Model | ASUS Vivobook 16 X1607CA, Windows 11 Home | Thin laptop, so expect it to slow down under long loads |
| CPU | Intel Core Ultra 5 225H, 14 cores | Fast enough for speech recognition and speech output |
| GPU | Intel integrated graphics, no NVIDIA card | No CUDA. Keep it for the 3D scene and run the language model on the CPU |
| NPU | Intel AI Boost, [13 TOPS](https://www.intel.com/content/www/us/en/products/sku/241749/intel-core-ultra-5-processor-225h-18m-cache-up-to-4-90-ghz/specifications.html) | Leave it out of version 1 |
| RAM | 16 GB DDR5-5600 in one channel, 4.3 GB free when checked | Close other apps when running the assistant |
| Disk | 81 GB free on D:, 25 GB free on C: | Keep models and price data on D: |
| Tools | Python 3.14, Node 24, Git and Docker installed | Use a separate Python 3.11 environment, since 3.11 was already installed and works |

Windows reports two memory positions with one filled. Intel requires [dual-channel memory](https://www.intel.com/content/www/us/en/products/sku/241749/intel-core-ultra-5-processor-225h-18m-cache-up-to-4-90-ghz/specifications.html) for full Arc graphics, which is probably why this GPU shows as plain “Intel Graphics”. An owner of [the same laptop model](https://community.intel.com/t5/Graphics/Intel-Graphics-vs-Intel-Arc-Graphics-confusion-with-single-vs/m-p/1752780) added a matching stick and saw one graphics benchmark go from about 10 to 20 fps, though they also changed the driver. Check for the empty slot before buying.

**Assumptions, all easy to change:**

- Push-to-talk first, with hands-free listening added later.
- The user enters their own routine in the app, so no routine is built in. Connecting Google Calendar is optional.
- Reminders work while the assistant is running and its browser tab is open.
- Little React experience, so the frontend stays small and most logic lives in Python.

## System architecture

A small React page handles the microphone, chat, sound and 3D model. A Python backend on the same laptop does everything else, and the two talk over one WebSocket.

*Diagram: Version 1 runs every model on the laptop (system architecture · browser, laptop backend, outside services)*

Browser app (React and Three.js)\
Python backend on the laptop (FastAPI)\
Outside service\
Mic and text chat · push to talk at first · or type a message\
3D model · glow follows the voice, frame by frame · idle, listening, thinking, speaking states\
Audio player · plays speech chunks · measures loudness\
Speech to text · Moonshine, on CPU · typed text skips this\
Context · date, schedule and · saved facts for · this question\
Local model · Qwen3.5 4B, on CPU · short spoken replies · picks the tool\
Text to speech · Kokoro, on CPU · sentence by sentence\
Memory (SQLite) · routine entered by the user, tasks, saved facts · habit log and past conversations\
Routine skill · schedule and tasks, · reminders, · habit log\
Quant skill · later version, · added beside routine\
Google Calendar · optional: read the events the user already keeps there

**One spoken question, step by step:**

1. You hold a key and speak. The browser streams microphone audio to the backend.
2. Speech to text returns the words. Typed messages join here, so voice and text share one conversation.
3. The backend adds the current date and time, today’s schedule and any saved facts that match.
4. The local model answers, or calls a routine tool such as adding a reminder.
5. Each finished sentence becomes audio immediately, so speech starts before the full answer is ready.
6. The browser plays the audio and measures its loudness. That loudness drives the glow, so light and voice share one clock.

**What leaves the laptop:** nothing, unless the user connects Google Calendar. Then the app asks Google for that calendar every 10 minutes and sends nothing else. Voice audio, conversations and saved facts stay in local files.

**Reminders start from the backend.** A small scheduler checks for due items and sends a spoken message without waiting for a question. Browsers block sound until you click the page once, so the app opens with a Start button.

**WebSocket messages:**

| Direction | Message | Purpose |
| --- | --- | --- |
| Browser to backend | `audio_chunk`, `audio_end` | Microphone audio while the key is held |
| Browser to backend | `text` | A typed message |
| Browser to backend | `stop` | Interrupt the current answer |
| Backend to browser | `state` | Listening, thinking, speaking or idle |
| Backend to browser | `transcript`, `token` | Your words and the reply as they arrive |
| Backend to browser | `speech_chunk` | 24 kHz audio, tagged with its sentence number |

## Recommended tech stack

Every choice below runs on Windows without an NVIDIA card. Versions and licences were checked on 22 December 2026.

| Layer | Choice | Why | Fallback |
| --- | --- | --- | --- |
| Local model | [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF), 4-bit, thinking off | Apache 2.0, follows a conversation far better than 2B, 2.7 GB download, about 3.4 GB of memory | Qwen3.5 2B: faster and about 2 GB less memory, but it misreads follow-ups |
| Model runner | [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) server, Vulkan build | Ready-made for Windows. Run it on the CPU with 4 threads | The same build on the Intel GPU, which was slower here |
| Speech to text | [Moonshine](https://github.com/moonshine-ai/moonshine) English | MIT, built for live streaming, Windows package | [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), larger, 6.34% average word error rate |
| Text to speech | [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M) through [kokoro-onnx](https://pypi.org/project/kokoro-onnx/) | Apache 2.0, natural voice, 325 MB full-size file | Piper, usually faster but less natural |
| Backend | Python 3.11 with FastAPI | You are strong in Python | [Pipecat](https://pypi.org/project/pipecat-ai/) once you want hands-free conversation |
| Storage | SQLite | One local file, no database server to run | None needed |
| Frontend | Vite, React 19, TypeScript | Standard, with many examples | None needed |
| 3D | React Three Fiber 9, drei, react-postprocessing | Stable versions, glow effect built in | Fiber 10 once it leaves alpha |

**Use Python 3.11.** kokoro-onnx does not support Python 3.14 yet, and Moonshine lists support only up to 3.12. Both installed and ran on 3.11.

**Gemma 4 E4B is the main rival** to Qwen3.5 4B, but its [smallest download is 6.6 GB](https://ollama.com/library/gemma4). That is too much beside a browser and speech models in 16 GB.

**Measured on this laptop** on 22 December 2026, with the character on screen at 30 fps, 4 processor threads and turbo boost off:

| Measurement | Qwen3.5 2B | Qwen3.5 4B |
| --- | --- | --- |
| Answer speed, one 50-token answer | 13.7 tokens per second | 6.3 tokens per second |
| Question to first spoken word, 8 questions each | 3.1 to 8.3 seconds | 2.9 to 10.1 seconds |
| Free memory with everything open | 3.9 GB | 1.6 GB |
| Character frame rate | 30 fps (capped) | 30 fps (capped) |

- **Turbo boost matters.** With it on, the 4B model reached about 8 tokens per second beside the character, but the laptop was logged at 89°C. It is now off to keep the laptop cooler.
- **The voice is the slowest step.** Kokoro took about 1 second for a two-word opening and 3 to 6 seconds for a sentence of 10 or more words. Recognising the question took 0.7 to 1.5 seconds.
- **Drawing the character slows the model.** With boost on, the 2B model fell from about 20 to 8 tokens per second when the character ran at 60 fps.
- **The 2B model makes planning mistakes.** Told the user woke at nine, it still suggested waking at seven. Python has to work out the schedule, with the model only wording it.
- **Not tested:** a real person speaking into the microphone. The test questions were computer-generated speech.

## Routine skill and memory

Python handles dates, times and reminders, and the model only turns them into conversation. Small models make mistakes with dates, so every schedule answer should come from a tool or from today’s stored schedule.

**What version 1 can do:**

These examples assume the user has finished the first-run setup below.

| You say | What happens |
| --- | --- |
| “What’s my day look like?” | Reads out today’s schedule and open tasks |
| “What’s next?” | Gives the next item and how long until it starts |
| “Remind me to call home at 7” | Saves a reminder and speaks it at 7 |
| “I finished my workout” | Marks the task or habit done for today |
| “Remember I don’t take calls before 10” | Saves a fact to use in later answers |
| “How was my week?” | Summarises habits done and missed, counted by Python |

It can also start conversations itself, with a morning briefing and a short evening check-in at times you choose.

**First-run setup.** A new user has an empty schedule, so the assistant asks for the routine before anything else:

1. It asks for the user’s name, wake-up time and usual weekday, by voice or text.
2. The model turns the answer into a table of activities, days and times.
3. The user corrects that table on screen and picks which items need reminders.
4. The user chooses times for the morning briefing and evening check-in, then saves.

Nothing is saved until the user confirms the table, because a small model can mishear or misplace a time. The same table stays available as a Routine page for later changes.

**Tools the model can call:**

- `get_schedule(day)`
- `add_reminder(text, time)`
- `mark_done(item)`
- `add_task(text, due)`
- `remember(fact)`
- `habit_summary(period)`

* `propose_routine_change(activity, days, start, end)`, which always waits for the user’s confirmation

**Memory** is a single SQLite file holding the schedule copy, tasks, reminders, habit log, saved facts and conversations. A settings page lists the saved facts, so you can correct or delete them.

**Optional Google Calendar.** The user pastes their calendar's [secret iCal address](https://support.google.com/calendar/answer/37648), so no Google Cloud project or sign-in is needed. It is read-only: events join the schedule, free time, reminders and briefings, and nothing is written back. The address stays in the local database. Adding events from the assistant would need a Google sign-in, so it is left for later.

## Adding quant later as a skill

Build the routine features as the first skill in a `skills` folder, and quant can be added without touching the voice, chat or 3D code. Each skill folder holds three things:

- **Instructions:** a short prompt that says what the skill does and when to use it.
- **Tools:** Python functions the model may call.
- **Data:** its own tables, kept apart from your routine.

Only the active skill’s tools go to the model, which keeps prompts short and tool choice reliable. The future quant skill would bring historical prices, statistics, backtesting and research notes, and stay research-only. Whether it needs a cloud model for harder maths can be decided then.

## CAD-to-frontend pipeline and reactive lighting

The character bust is built and ready for the frontend: `avatar.glb`, 4.0 MB and 95,176 triangles. It comes with `avatar-controller.js`, which already drives the glow, mouth, blinking and head movement. Both are in the project’s `avatar` folder, with the Blender source.

### What is in the model

| Part names | What it is | What moves or glows |
| --- | --- | --- |
| `glow_headphone_L`, `glow_headphone_R` | Headphone rings and stems | Glow |
| `glow_collar` | Neck and collar strips | Glow |
| `glow_chest_L`, `glow_chest_R` | Chest lights | Glow |
| `glow_shoulder_L`, `glow_shoulder_R` | Shoulder joints | Glow |
| `glow_base_inner`, `glow_base_outer` | Rings on the base | Glow |
| `beam` | Transparent light column on the base | Brightens with the voice |
| `armour`, `armour_core` | Body armour | Grid lines on the silver plates brighten slightly |
| `head` | Face and mouth | Seven blend shapes, listed below |
| `eye_L`, `eye_R` | Eyes | Glance around |
| `hair`, `glasses`, `glasses_lenses`, `headphone_shell` | Other head parts | Move with the head |
| `base_body` | Base | Stays still |

- **Groups:** `avatar` is the root. `bust` holds everything above the base, and `head_group` inside it turns the head.
- **Blend shapes:** `jawOpen`, `mouthClose`, `mouthFunnel`, `mouthSmile`, `browInnerUp`, `eyeBlinkLeft` and `eyeBlinkRight`.
- **Sides:** L and R mean the character’s own left and right.
- **Placement:** units are metres, the character faces +Z, and it stands about 0.55 m tall with its origin under the base.

### If you change the model

1. Edit the Blender file, keep every name above, and export a new `.glb`.
2. Stay under about 100,000 triangles and 5 MB. At that size, no extra compression is needed.
3. Run `npx @gltf-transform/cli inspect avatar.glb` to check the size and mesh list.

### Making it glow with the voice

Connect the speech audio to the controller and call its update once per frame. It reads loudness from the same audio the user hears, so light and voice stay together.

```tsx
function Avatar({ audioContext, speech, state }) {
  const { scene } = useGLTF('/avatar.glb');
  const avatar = useMemo(() => new AvatarController(scene), [scene]);

  // speech = the audio node that carries the voice.
  // Connect it to audioContext.destination elsewhere, so it is also heard.
  useEffect(() => {
    avatar.connect(audioContext, speech);
    return () => avatar.disconnect();
  }, [avatar, audioContext, speech]);

  // The controller knows 'idle', 'listening' and 'thinking'
  useEffect(() => {
    avatar.setState(state === 'speaking' ? 'idle' : state);
  }, [avatar, state]);

  useFrame((_, dt) => avatar.update(dt));
  return <primitive object={scene} />;
}
```

Add `<Bloom luminanceThreshold={1} mipmapBlur />` inside an `<EffectComposer>` for the halo. [Bloom is selective by default](https://react-postprocessing.docs.pmnd.rs/effects/bloom), so only materials brighter than 1 with `toneMapped` set to `false` will glow. The controller does not set `toneMapped`, so set it once on each `glow_` material after loading.

| State | What the controller does |
| --- | --- |
| Idle | Lights breathe slowly, with blinks, glances and slight head movement |
| Listening | Lights are brighter and pulse, and the head tilts |
| Thinking | Light chases from part to part, and the eyes look away |
| Speaking | All lights follow loudness and the mouth moves. This starts by itself when audio plays |

In the listening state the lights pulse at a fixed rate. Making them follow the user’s microphone would be a small addition later.

**Keep the character light.** Cap it at 30 fps, cap the pixel ratio at 1.5 and use one shadow-casting light at most. The GPU can draw it at 60 fps, but that slows the language model and adds heat.

**Lip movement.** The mouth already opens, rounds and closes with the sound, which is an approximation rather than true lip-sync. For exact mouth shapes, [HeadAudio](https://github.com/met4citizen/HeadAudio) detects them from the audio in the browser, but the head would need a fuller set of mouth blend shapes.

## Phased build plan

Test the laptop first, including the finished character, then build the assistant as text, add voice, and connect the character last.

1. **Measure the laptop (done).** Qwen3.5 4B and 2B, Moonshine, Kokoro and the character were timed separately and together.
   - The scripts and raw results are in the project’s GitHub repository.
   - The 4B model needed 8 tokens per second and reached 6.3, so the first versions used 2B. The user switched to 4B on 22 December 2026, because 2B misread too many follow-up messages.
   - The character held 30 fps throughout, so the hair can stay as it is.
2. **Text chat (done).** Build the FastAPI backend, WebSocket and a plain chat page with streaming replies and a stop button.
   - Done when a 10-message conversation works and a reload keeps the history.
3. **Routine skill (done).** Add first-run setup, the Routine page, memory and the seven routine tools, all tested by typing.
   - Done when a new user can set up a routine from empty, and 30 typed questions about two different sample routines are answered correctly.
   - All 30 passed, in about 0.8 seconds each. So did 15 more with different wording, after fixes based on some of them, so real use will score lower.
   - The model picks one of 19 actions and Python words the answer. Asking for the name, briefing times and which items need reminders moved to phase 5, where they are used.
4. **Voice.** Add push-to-talk, speech to text, and sentence-by-sentence speech.
   - Done when the first spoken word arrives within 2.5 seconds on most of 20 test questions.

     Phase 1 measured 3 to 8 seconds. To close the gap, recognise speech while the user is still talking, start with a short opening phrase, and compare Piper with Kokoro.
5. **Reminders and briefings (done).** Add the scheduler, morning briefing, evening check-in and optional Google Calendar reading.
   - Done when a full day of reminders arrives on time, with none missed or repeated.
   - A simulated full day passed, including a closed page, a busy moment and midnight. A separate test covers restarts. Two real reminders arrived within a second or so of their time.
   - Google Calendar replaced the planned Notion import at the user's request.
6. **The character.** Load `avatar.glb`, connect the speech audio to its controller, and tune the glow, lighting and camera.
   - Done when all four states show correctly, the glow matches the voice by eye, and the page holds 30 fps while the assistant talks.

**After version 1:** the quant skill, hands-free listening, adding events to Google Calendar, and a desktop app so reminders work without a browser tab.

**Suggested project layout:**

```
assistant/
  backend/
    main.py          FastAPI app and WebSocket
    speech/          speech to text, text to speech
    brain/           local model, context, skill loader
    memory/          SQLite
    scheduler.py     reminders and briefings
    skills/
      routine/       instructions, tools, tables
      quant/         later version
    tests/
  frontend/
    src/audio/       microphone, player, analyser
    src/avatar/      3D scene and lighting
    src/chat/        messages and input
    src/avatar/avatar-controller.js
    public/avatar.glb
  cad/               Blender file and reference image
```

## Risks and open choices

The slow first word is now the biggest risk, and the 4B model adds about 2 seconds to answers it has to think about.

| Risk | What to do |
| --- | --- |
| 4B is too slow or too large on some computers | Set `ASSISTANT_MODEL` to another model and rerun the question sets |
| Slow first word | Recognise speech as it arrives, open with a short phrase, and compare Piper |
| Local model picks the wrong tool | Keep to seven tools and test with 30 sample questions |
| Wrong date or time in a reminder | Let Python work out the time, then have the assistant repeat it back |
| Missed reminders when the tab is closed | Show missed ones on reopening, and move to a desktop app later |

**Choices for you, none urgent:**

- [ ] Will one person use each copy of the app, or should several people have separate profiles?
- [ ] Will you add the second memory stick?
