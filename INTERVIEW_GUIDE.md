# Interview walkthrough

## 30-second project pitch

“MASSIST is a browser-based Hinglish-to-English speech translation demo. The browser records one short utterance and sends it to a FastAPI endpoint. The endpoint transcribes it with Groq-hosted Whisper, translates it with GPT-OSS 20B, then returns English WAV audio from Orpheus. The page shows both texts and stage timings. I start the end-to-end clock when the speaker presses Stop and stop it when audio playback begins, so it includes upload, provider work, transfer, and browser startup.”

## Live run

1. Before the call, put a Groq key in `.env` and run `docker compose up --build`.
2. Open `http://localhost:8000` and allow microphone access.
3. Select test T01 and say it naturally. Point out transcript, translation, audio, per-stage latency, and stop-to-playback latency.
4. Repeat with T03 (code-switching), T05 (similar numbers), and T10 (pause).
5. If reviewers ask for the full benchmark, run T01-T10, download the CSV, and show the average and slowest values. Do not quote the pending README table before you have real measurements.
6. Stop the app with Ctrl+C.

## Architecture points to explain

- **Clock:** the browser timestamps the Stop action and the first `playing` event. The API cannot know the exact browser playback start, so the client reports that final metric back to `/api/metrics` for server logs.
- **Why hosted models:** the assignment targets a basic laptop. Hosted speech recognition and translation avoid loading large models locally; only a short clip and text cross the network.
- **TTS choice:** Orpheus returns WAV from the API, so the endpoint can return actual translated audio bytes. It is currently configured for an English voice.
- **Privacy:** no source audio or transcript is saved by the app. Audio is still sent to Groq; read the provider data policy before using sensitive speech.
- **Failure path:** the server distinguishes rate limits, timeouts, credential/model access errors, empty speech, unsupported formats, and general provider errors. It returns any intermediate transcript/translation that is already available.
- **Concurrency:** network calls run in a FastAPI worker thread so a synchronous HTTP client does not block the event loop. A shared `httpx.Client` reuses connections.
- **Trade-off:** a sequential three-stage pipeline is simple to debug and time. It waits for the complete WAV before playback, so it does not reduce latency through streaming.

## Likely questions

### What happens if Groq returns 429?

The request stops at the failing stage and the UI shows a retry-after-a-moment message. The API does not automatically retry and burn the same limited quota again. For a production system, I would add a separately evaluated fallback provider with explicit cost, quality, and latency limits.

### Why is the 10-second result not in the README yet?

“I don't have real measurements for this machine yet, so I left the results pending instead of inventing numbers. The page measures the user-visible interval and exports the ten-case timing CSV. Once a key is configured, I can run the same cases and put actual results in the README.”

### How would you switch to a 30-second sentence?

Set `MAX_AUDIO_SECONDS=30` in `.env`, rebuild/restart, and the recorder cap updates from `/api/config`. The server byte limit and provider upload limit still apply; for longer clips I would also test chunking and the provider's duration behavior.

### How would you add another target language?

The translator uses `TARGET_LANGUAGE` from the environment. I would also select a TTS model and voice that natively support that language, verify names and number pronunciation, update the visible direction, then rerun the ten-case quality and latency checks. Translation-only support does not guarantee speech support.

### How do you know the translation is correct?

The ten reference meanings are a small manual evaluation set, not a formal benchmark. Compare each translation for meaning, names, dates, and amounts; report Pass/Partial/Fail and describe exact misses. The prepared project does not claim that review has happened yet.

### What would you optimize first?

Use the measured stage table to identify the largest component. Then compare one change at a time on the same sentences and network. For example, compare Whisper Turbo against the larger Whisper model or compare the speech output strategy. Report both latency and translation/voice quality, not latency alone.

## Be ready to change

Use the requested 30-second cap change as the small live edit. Change the `.env` value, restart Compose, and show the new limit in the browser. If a reviewer asks to change target language, explain that the translation target is configurable but the TTS voice must also support the new language; do not claim the English voice works for unsupported languages.
