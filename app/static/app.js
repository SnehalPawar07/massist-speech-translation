const state = {
  config: null,
  recorder: null,
  stream: null,
  chunks: [],
  limitTimer: null,
  stopStartedAt: null,
  stopWasAutomatic: false,
  audioUrl: null,
  firstPlayHandled: false,
  activeResult: null,
  measurements: {},
};

const $ = (id) => document.getElementById(id);
const recordButton = $("recordButton");
const statusLine = $("status");
const audioPlayer = $("audioPlayer");
const testSelect = $("testCase");

function setStatus(message, kind = "normal") {
  statusLine.textContent = message;
  statusLine.className = `record-status ${kind}`;
}

function showText(id, text) {
  const node = $(id);
  node.textContent = text || "No text returned.";
  node.classList.toggle("placeholder", !text);
}

function setRecording(isRecording) {
  recordButton.classList.toggle("is-recording", isRecording);
  recordButton.setAttribute("aria-label", isRecording ? "Stop recording" : "Start recording");
  $("recordButtonText").textContent = isRecording ? "Stop and translate" : "Start recording";
}

function formatMs(value) {
  return `${(value / 1000).toFixed(2)} s`;
}

function renderMeasurements() {
  if (!state.config) return;
  const rows = $("benchmarkRows");
  rows.replaceChildren();
  const measured = Object.values(state.measurements);
  for (const item of state.config.test_cases) {
    const record = state.measurements[item.id];
    const row = document.createElement("tr");
    const values = [
      item.id,
      record ? formatMs(record.stt_ms) : "Pending",
      record ? formatMs(record.translation_ms) : "Pending",
      record ? formatMs(record.tts_ms) : "Pending",
      record ? formatMs(record.client_total_ms) : "Pending",
    ];
    values.forEach((value, index) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (!record && index > 0) cell.className = "pending";
      row.append(cell);
    });
    rows.append(row);
  }
  const totals = measured.map((result) => result.client_total_ms);
  if (totals.length) {
    const average = totals.reduce((sum, value) => sum + value, 0) / totals.length;
    const slowest = Math.max(...totals);
    $("benchmarkSummary").textContent = `${measured.length} / 10 · avg ${formatMs(average)} · slowest ${formatMs(slowest)}`;
  } else {
    $("benchmarkSummary").textContent = "0 / 10 measured";
  }
}

function loadSavedMeasurements() {
  try {
    state.measurements = JSON.parse(localStorage.getItem("massist-latency-v1") || "{}");
  } catch {
    state.measurements = {};
  }
  renderMeasurements();
}

async function loadConfig() {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error("Could not load app configuration.");
  state.config = await response.json();
  $("sourceLanguage").textContent = state.config.source_language;
  $("targetLanguage").textContent = state.config.target_language;
  $("headlineTarget").textContent = state.config.target_language;
  $("footerDirection").textContent = `${state.config.source_language} → ${state.config.target_language}`;
  document.title = `MASSIST | ${state.config.source_language} to ${state.config.target_language}`;
  $("recordLimit").textContent = `Up to ${state.config.max_audio_seconds} seconds`;
  for (const item of state.config.test_cases) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = `${item.id} · ${item.category}`;
    testSelect.append(option);
  }
  renderMeasurements();
  if (!state.config.api_key_configured) {
    setStatus("Add GROQ_API_KEY to .env before recording. The test set is ready below.");
  }
}

testSelect.addEventListener("change", () => {
  const item = state.config?.test_cases.find((entry) => entry.id === testSelect.value);
  $("testPrompt").textContent = item
    ? `${item.prompt}  (${item.note})`
    : "Choose a case to see the script, then say it aloud.";
});

function chooseRecordingType() {
  const preferred = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  return preferred.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    setStatus("This browser cannot record audio here. Try the latest Chrome or Edge on localhost.", "error");
    return;
  }
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const mimeType = chooseRecordingType();
    state.recorder = new MediaRecorder(state.stream, mimeType ? { mimeType } : undefined);
    state.chunks = [];
    state.recorder.addEventListener("dataavailable", (event) => {
      if (event.data?.size) state.chunks.push(event.data);
    });
    state.recorder.addEventListener("stop", processRecording, { once: true });
    state.recorder.start();
    setRecording(true);
    setStatus("Listening. Press Stop when you finish speaking.");
    state.limitTimer = window.setTimeout(
      () => stopRecording(true),
      state.config.max_audio_seconds * 1000,
    );
  } catch (error) {
    const message = error?.name === "NotAllowedError"
      ? "Microphone access was blocked. Allow it in the browser address bar and try again."
      : "Could not start the microphone. Check the selected input device.";
    setStatus(message, "error");
  }
}

function stopRecording(automatic = false) {
  if (!state.recorder || state.recorder.state === "inactive") return;
  clearTimeout(state.limitTimer);
  state.stopStartedAt = performance.now();
  state.stopWasAutomatic = automatic;
  state.recorder.stop();
  state.stream?.getTracks().forEach((track) => track.stop());
  state.stream = null;
  setRecording(false);
  setStatus(automatic ? "Time limit reached. Sending your sentence…" : "Sending your sentence…");
}

function decodeHeader(value) {
  if (!value) return "";
  try { return decodeURIComponent(value); } catch { return value; }
}

async function processRecording() {
  const mimeType = state.recorder?.mimeType || "audio/webm";
  const blob = new Blob(state.chunks, { type: mimeType });
  const caseId = testSelect.value;
  if (blob.size < 300) {
    setStatus("No audio was captured. Check the microphone and try again.", "error");
    return;
  }

  recordButton.disabled = true;
  try {
    const form = new FormData();
    const extension = mimeType.includes("mp4") ? "mp4" : mimeType.includes("wav") ? "wav" : "webm";
    form.append("file", blob, `speech.${extension}`);
    if (caseId) form.append("case_id", caseId);
    const response = await fetch("/api/translate", { method: "POST", body: form });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      if (body.transcript) showText("transcript", body.transcript);
      if (body.translation) showText("translation", body.translation);
      throw new Error(body.detail || `Request failed (${response.status}).`);
    }

    const sttMs = Number(response.headers.get("X-STT-Ms") || 0);
    const translationMs = Number(response.headers.get("X-Translation-Ms") || 0);
    const ttsMs = Number(response.headers.get("X-TTS-Ms") || 0);
    const serverTotalMs = Number(response.headers.get("X-Server-Total-Ms") || 0);
    const requestId = response.headers.get("X-Request-ID") || "unknown";
    showText("transcript", decodeHeader(response.headers.get("X-Transcript")));
    showText("translation", decodeHeader(response.headers.get("X-Translation")));
    $("sttLatency").textContent = formatMs(sttMs);
    $("translationLatency").textContent = formatMs(translationMs);
    $("ttsLatency").textContent = formatMs(ttsMs);
    $("totalLatency").textContent = "Waiting for playback…";
    state.activeResult = { stt_ms: sttMs, translation_ms: translationMs, tts_ms: ttsMs, server_total_ms: serverTotalMs, request_id: requestId, case_id: caseId };
    state.firstPlayHandled = false;

    if (state.audioUrl) URL.revokeObjectURL(state.audioUrl);
    state.audioUrl = URL.createObjectURL(await response.blob());
    audioPlayer.hidden = false;
    audioPlayer.src = state.audioUrl;
    audioPlayer.load();
    try {
      await audioPlayer.play();
      setStatus("Translation ready. Playing audio now.", "success");
    } catch {
      setStatus("Your browser blocked autoplay. Press Play on the audio control.", "error");
      audioPlayer.focus();
    }
  } catch (error) {
    setStatus(error.message || "Translation failed. Please try again.", "error");
  } finally {
    recordButton.disabled = false;
    state.chunks = [];
  }
}

audioPlayer.addEventListener("playing", () => {
  if (state.firstPlayHandled || !state.activeResult || state.stopStartedAt === null) return;
  state.firstPlayHandled = true;
  const clientTotalMs = Math.round(performance.now() - state.stopStartedAt);
  $("totalLatency").textContent = formatMs(clientTotalMs);
  const row = {
    case_id: state.activeResult.case_id,
    stt_ms: state.activeResult.stt_ms,
    translation_ms: state.activeResult.translation_ms,
    tts_ms: state.activeResult.tts_ms,
    server_total_ms: state.activeResult.server_total_ms,
    ...state.activeResult,
    client_total_ms: clientTotalMs,
    measured_at: new Date().toISOString(),
  };
  if (row.case_id) {
    const { request_id: _requestId, ...storedRow } = row;
    state.measurements[row.case_id] = storedRow;
    try { localStorage.setItem("massist-latency-v1", JSON.stringify(state.measurements)); } catch { /* Keep the live result even if storage is full. */ }
    renderMeasurements();
  }
  console.info("[MASSIST latency]", row);
  fetch("/api/metrics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request_id: state.activeResult.request_id, case_id: row.case_id, client_total_ms: clientTotalMs }),
  }).catch(() => console.warn("MASSIST could not send playback timing to the server log."));
  setStatus("Translation ready. Audio is playing.", "success");
});

recordButton.addEventListener("click", () => {
  if (state.recorder && state.recorder.state === "recording") stopRecording(false);
  else startRecording();
});

$("downloadCsv").addEventListener("click", () => {
  const headings = ["case_id", "stt_ms", "translation_ms", "tts_ms", "client_total_ms", "server_total_ms", "measured_at"];
  const rows = Object.values(state.measurements)
    .sort((a, b) => a.case_id.localeCompare(b.case_id))
    .map((item) => headings.map((field) => JSON.stringify(item[field] ?? "")).join(","));
  const csv = [headings.join(","), ...rows].join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "massist-latency-results.csv";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
});

setRecording(false);
loadSavedMeasurements();
loadConfig().catch((error) => setStatus(error.message, "error"));
