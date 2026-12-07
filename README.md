# MASSIST: Real-Time Speech Translation System

**Chosen direction: Hinglish (Hindi + English) → English.** This matches the assignment example and gives the output an English voice.

MASSIST records up to 15 seconds in the browser, transcribes with Groq-hosted Whisper, translates with GPT-OSS 20B through Groq, and generates English speech with Groq Orpheus. The browser plays the returned WAV and displays transcript, translation, per-stage times, and stop-to-play time.

## Status

The project and ten-case test harness are ready. **Live latency measurements and translation quality ratings are still pending:** no Groq API key was available while the project was prepared, so this README does not invent results. Add a key to `.env`, record all ten scripts in the browser, download the CSV, and replace the pending cells below before presenting measured performance.

## Run it

### Docker (recommended)

1. Install Docker Desktop and start its engine.
2. Create a Groq API key at [console.groq.com/keys](https://console.groq.com/keys), copy `.env.example` to `.env`, and set the key in `GROQ_API_KEY`.
3. From this folder, run:

   ```powershell
   docker compose up --build
   ```

4. Open [http://localhost:8000](http://localhost:8000), allow microphone access, select a test sentence or leave **Live demo**, and press **Start recording**.
5. Press **Stop and translate** when you finish. Playback starts automatically when the browser permits it; if autoplay is blocked, press Play on the audio control.
6. Stop the service with `Ctrl+C`.

Docker maps the service to `127.0.0.1` on the host. Voice audio is not written to disk by this app.

### Run with Python

Requires Python 3.11 or newer.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set GROQ_API_KEY, then:
uvicorn app.main:app --reload
```

Open [http://localhost:8000](http://localhost:8000). Browser microphone access is supported on localhost or HTTPS.

## Architecture

```text
Browser microphone
   │ WebM/Opus audio (stopped by user or 15-second cap)
   ▼
FastAPI /api/translate
   ├── Groq Whisper Large V3 Turbo ──> Hinglish transcript
   ├── Groq Chat Completions / GPT-OSS 20B ──> English translation
   └── Groq Orpheus English TTS ──> WAV audio bytes
   │
   ├── HTTP headers carry transcript and stage times
   └── Browser plays WAV and measures stop-to-first-playback
```

The browser records one short clip and sends it once. The FastAPI endpoint calls each service sequentially and returns WAV bytes. The API key stays on the server; the browser only receives transcript, translated text, timing headers, and speech audio. A reusable `httpx.Client` keeps its connection pool warm. Provider calls have a finite timeout and automatic retries are not added, so a rate limit does not create repeated hidden requests.

### Latency clock

The browser clock starts immediately when the user presses **Stop and translate** (or when the 15-second recording cap stops the recorder). It stops on the audio element's first `playing` event. That end-to-end value includes upload, all provider calls, audio transfer, browser decode, and playback startup. Per-stage values are server-side wall times around each Groq request. The server also logs its own total; `/api/metrics` records the browser's stop-to-playback time after playback begins.

This is a push-to-stop design, not voice activity detection. It makes the clock boundary explicit and avoids cutting off a pause mid-sentence. The UI automatically stops at the configured duration. To try the assignment's 30-second live change, set `MAX_AUDIO_SECONDS=30` in `.env` and restart the app.

## Ten-sentence test set

The scripts, categories, notes, and reference translations are in [`test_set/sentences.json`](test_set/sentences.json). They cover names, times, dates, amounts, mixed English/Hindi speech, number corrections, place names, light background noise, and a deliberate mid-sentence pause. Speak them with your own voice; do not use another person's recording without consent.

Choose a case in the page before each recording. The page keeps only timing values, case IDs, and run timestamps in browser local storage; it does not save the audio or transcript. Use **Download CSV** after the run. Re-record a case to replace its previous value.

## Latency results

**Status: pending live run.** The values below are deliberately blank until they are measured on the demo laptop with a configured API key. Run all ten cases once in one session, then copy the downloaded CSV values into this table. Note the laptop, network, date, and whether light room noise was used. Stage times are in seconds.

| Case | STT | Translation | TTS | Stop to playback | Notes |
|---|---:|---:|---:|---:|---|
| T01 | pending | pending | pending | pending | Names and time |
| T02 | pending | pending | pending | pending | Amount |
| T03 | pending | pending | pending | pending | Mixed language |
| T04 | pending | pending | pending | pending | Date and instruction |
| T05 | pending | pending | pending | pending | Number contrast |
| T06 | pending | pending | pending | pending | Platform and gate numbers |
| T07 | pending | pending | pending | pending | Names and location |
| T08 | pending | pending | pending | pending | Health vocabulary |
| T09 | pending | pending | pending | pending | Background noise |
| T10 | pending | pending | pending | pending | 1.5-second pause |
| **Average** | pending | pending | pending | pending | Calculate from ten completed rows |
| **Slowest** | pending | pending | pending | pending | Identify the maximum for each column |

There is no measured optimization claim yet. The initial latency choices are the hosted Turbo ASR model, one short translation call with a bounded output, a warmed connection pool, and local browser capture. After measuring, identify the slowest stage from this table before choosing an optimization. Hosted network conditions, the API plan's rate limits, first-request warm-up, and playback policy can move the total above ten seconds.

## Translation quality check

The reference English meanings in the test set are a small human-readable check, not a claim of independent ground-truth evaluation. After running the set, compare each output with its reference and mark **Pass**, **Partial**, or **Fail** for meaning, names, dates, and amounts. Add the counts and the exact failure cases here before presenting. No such ratings are claimed in this prepared copy.

## Failure behavior and limits

- Empty or silent recordings return a clear message instead of crashing.
- Unsupported media types and oversized uploads are rejected before an API call.
- A Groq 429 response is identified as a rate limit. Network timeouts, invalid credentials/model access, and provider errors get stage-specific messages.
- If translation or TTS fails, any transcript or translation already produced is returned to the page with the error. The browser can retry after the issue is resolved.
- This build does not silently retry provider calls or use a second translation model; it degrades clearly and avoids compounding a rate limit.
- It handles short, single-utterance clips. It does not stream partial transcripts or partial synthesized speech.
- English TTS is the target voice. Name and number pronunciation must be listened to in the demo; the reference text does not prove pronunciation quality.
- Browser autoplay can be blocked by browser policy. The page then exposes the audio control for a manual Play action; the end-to-end metric records the actual first playback.
- Groq is a hosted dependency for all three stages. A network outage or exhausted quota prevents a complete spoken result.

## Models, services, dependencies, and terms

| Component | Use | License or service terms |
|---|---|---|
| Whisper Large V3 Turbo through Groq | Multilingual transcription | The upstream Whisper code and weights are MIT licensed. This project calls Groq-hosted inference, governed by Groq's current service and model terms. The hosted deployment is not redistributed here. |
| OpenAI GPT-OSS 20B through Groq | Text translation | OpenAI's GPT-OSS weights are Apache 2.0; this app uses Groq-hosted inference, governed by Groq's current service and model terms. |
| Groq Orpheus English TTS | Generate English WAV | Hosted service; use is governed by Groq's current service and model terms. The service supports English and Arabic voices; this project selects English. |
| FastAPI 0.165.2 | HTTP API and static page | MIT |
| httpx 0.29.0 | Reusable HTTP client | BSD-3-Clause |
| python-dotenv 1.2.4 | Local environment-file loading | BSD-3-Clause |
| python-multipart 0.0.34 | Audio upload parsing | Apache-2.0 |
| Uvicorn 0.55.0 | ASGI server | BSD-3-Clause |
| Docker `python:3.12-slim` image | Repeatable runtime | Python and Debian base-image terms; installed dependency terms are listed above. |

The selected model IDs and API key are environment settings in `.env`; they are not embedded in code. Recheck the provider's model catalog, limits, and terms before a later deployment because hosted options can change. Sources: [Groq speech-to-text](https://console.groq.com/docs/speech-to-text), [Groq GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b), [Groq text-to-speech](https://console.groq.com/docs/text-to-speech), [Groq rate limits](https://console.groq.com/docs/rate-limits), [Groq data handling](https://console.groq.com/docs/your-data), [Whisper license](https://github.com/openai/whisper/blob/main/LICENSE), [GPT-OSS announcement and license](https://openai.com/index/introducing-gpt-oss/), [FastAPI](https://pypi.org/project/fastapi/), [httpx](https://pypi.org/project/httpx/), [python-dotenv](https://pypi.org/project/python-dotenv/), [python-multipart](https://pypi.org/project/python-multipart/), and [Uvicorn](https://pypi.org/project/uvicorn/).

### Voice and privacy

The app does not save source recordings to disk or log transcript content. The voice clip is sent to Groq's hosted inference endpoints. Groq's current data documentation says inference data is not retained by default, while limited reliability/abuse monitoring can retain inputs and outputs for up to 30 days; its controls describe Zero Data Retention eligibility. Check the provider's current terms before using sensitive speech. This demo uses no persistent batch or fine-tuning feature.

## Engineering and AI disclosure

- `.env` is ignored by Git. Never paste or commit an API key.
- The app holds uploaded audio in request memory and does not create a recording archive.
- Dependencies are directly pinned in `requirements.txt`.
- ChatGPT Codex assisted with initial implementation, documentation, and the test-set structure. The assignment author should review the code, run the live demo, and be ready to explain every component.
- This folder is a repository-ready project. It has not been published to GitHub/GitLab and contains no fabricated multi-day commit history. Create a remote, make small meaningful commits as you complete the live run, and share that remote with the reviewers.

## Logs

```powershell
docker compose logs -f massist
```

Each successful turn logs the request and case IDs, stage times, server total, and input byte count. When playback begins, a second line logs the browser stop-to-playback total. Transcript, translation, API key, and voice bytes are not logged.

