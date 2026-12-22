# Phase 1 results: can this laptop run the assistant?

Measured on 22 December 2026 on an Intel Core Ultra 5 225H with 16 GB of single-channel memory and Intel integrated graphics.

**Decision:** version 1 uses Qwen3.5 2B on the processor with 4 threads, and the character is capped at 30 frames per second. The first spoken word is still too slow (3 to 8 seconds against a target of 2.5), which phase 4 has to fix.

## Everything running together, turbo boost off

This is how the laptop is now set up, so it is what the decision rests on.

| Measurement | Qwen3.5 2B | Qwen3.5 4B |
| --- | --- | --- |
| Answer speed (one 50-token answer) | 13.7 tokens/s | 6.3 tokens/s |
| Question to first spoken word (8 questions each) | 3.1 to 8.3 s | 2.9 to 10.1 s |
| Free memory with everything open | 3.9 GB | 1.6 GB |
| Character | 30 fps (capped) | 30 fps (capped) |

The rule set beforehand was to use 4B only if it reached 8 tokens per second with the browser open.

The voice (Kokoro) is the slowest step: about 1 second for a two-word opening, and 3 to 6 seconds for a sentence of 10 or more words.

## Earlier runs, turbo boost on

| Test | Result |
| --- | --- |
| 4B alone, graphics chip / processor | 9.8 / 11.7 tokens/s |
| 2B alone, graphics chip / processor | 18.9 / 19.9 tokens/s |
| 4B alone with 4, 6, 8, 14 threads | 11.6, 12.2, 12.7, 12.1 tokens/s |
| 4B on the processor beside the character at 30 fps, 4 / 14 threads | 7.7 / 8.1 tokens/s |
| 4B on the graphics chip beside the character at 60 fps | 2.5 tokens/s |
| Kokoro alone | 5 to 6 times faster than real time |
| Moonshine alone, 2 to 7 second clips | 0.2 to 0.8 s |

## Limits of these tests

- Speech recognition was tested on computer-generated speech, not a person at a microphone.
- The boost-off speeds come from one answer per model, and the first-word times from two short runs of four questions.
- Some combined runs stalled and were repeated. The cause was not confirmed; Chrome pausing a covered window is the likely one, and the script now prevents that.
- One run was discarded because turbo boost was switched off partway through it.
- Both models made planning mistakes. Told the user woke at nine, 2B still suggested waking at seven. Schedules should be worked out in Python, not by the model.
