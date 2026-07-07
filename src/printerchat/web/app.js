const state = {
  port: null,
  reader: null,
  writer: null,
  readLoopActive: false,
  pendingAck: null,
  serialBuffer: "",
  queue: [],
  topImage: "",
  frontImage: "",
  topStream: null,
  frontStream: null,
  printer: {
    hotend: null,
    hotendTarget: null,
    bed: null,
    bedTarget: null,
    position: {},
    sd: {},
  },
  printJob: {
    name: "",
    lines: [],
    layers: [],
    lineIndex: 0,
    currentLayer: null,
    streaming: false,
    paused: false,
    stopped: false,
    waitingForReview: false,
    bgcode: false,
  },
};

const $ = (id) => document.getElementById(id);

const serialStatus = $("serialStatus");
const aiStatus = $("aiStatus");
const jobStatus = $("jobStatus");
const portBadge = $("portBadge");
const terminalLog = $("terminalLog");
const commandQueue = $("commandQueue");
const queueBadge = $("queueBadge");
const findingsList = $("findingsList");
const ratingBadge = $("ratingBadge");
const loopStatus = $("loopStatus");

function logLine(message, direction = "sys") {
  const stamp = new Date().toLocaleTimeString();
  terminalLog.textContent += `[${stamp}] ${direction}> ${message}\n`;
  terminalLog.scrollTop = terminalLog.scrollHeight;
}

function setSerialStatus(text, mode = "idle") {
  serialStatus.textContent = text;
  serialStatus.className = `status-pill ${mode}`;
}

function setJobStatus(text, mode = "idle") {
  jobStatus.textContent = text;
  jobStatus.className = `status-pill ${mode}`;
}

function setLoopStatus(text) {
  loopStatus.textContent = text;
}

function updateQueueBadge() {
  const ready = state.queue.filter((item) => item.ok && item.checked).length;
  queueBadge.textContent = `${ready} ready`;
}

function updatePrintMetrics() {
  const job = state.printJob;
  $("fileNameValue").textContent = job.name || "--";
  $("layerCountValue").textContent = job.bgcode ? "Convert first" : job.layers.length ? String(job.layers.length) : "--";
  $("currentLayerValue").textContent = job.currentLayer == null ? "--" : String(job.currentLayer);
  const pct = job.lines.length ? Math.min(100, Math.round((job.lineIndex / job.lines.length) * 100)) : 0;
  $("printProgressValue").textContent = `${pct}%`;
  $("printProgressBar").value = pct;
  if (job.bgcode) {
    $("jobBadge").textContent = "BGCODE needs conversion";
  } else {
    $("jobBadge").textContent = job.name ? `${job.lines.length.toLocaleString()} lines` : "Upload a file";
  }
  updatePrintControls();
}

function updatePrintControls() {
  const job = state.printJob;
  const fileReady = Boolean(job.name && job.lines.length && !job.bgcode);
  $("startPrintBtn").disabled = !state.writer || !fileReady || job.streaming;
  $("pauseStreamBtn").disabled = !job.streaming || job.paused;
  $("resumeStreamBtn").disabled = !job.streaming || !job.paused;
  $("stopStreamBtn").disabled = !job.streaming;
}

async function fetchJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return data;
}

async function loadConfig() {
  const response = await fetch("/api/config");
  const data = await response.json();
  aiStatus.textContent = data.config.openai_api_key ? "AI ready" : "AI optional";
  aiStatus.className = data.config.openai_api_key ? "status-pill live" : "status-pill warn";
}

function renderFindings(result) {
  findingsList.innerHTML = "";
  const detection = result.detection;
  ratingBadge.textContent = detection.print_rating == null ? "No rating" : `${detection.print_rating}/10`;
  const items = [
    ...detection.failures.map((item) => `Failure: ${item}`),
    ...detection.observations,
  ];
  if (!items.length) {
    items.push("No visible defect detected.");
  }
  for (const item of items) {
    const li = document.createElement("li");
    li.textContent = item;
    findingsList.appendChild(li);
  }
}

function renderQueue(result, validated) {
  const steps = result.plan.steps || [];
  state.queue = steps
    .filter((step) => step.gcode)
    .map((step) => {
      const match = validated.find((item) => item.command === step.gcode || item.normalized === step.gcode);
      return {
        command: match?.normalized || step.gcode,
        ok: match?.ok !== false,
        error: match?.error || "",
        rationale: step.rationale || step.description || "",
        checked: match?.ok !== false,
      };
    });

  commandQueue.innerHTML = "";
  if (!state.queue.length) {
    const empty = document.createElement("div");
    empty.className = "queue-row";
    empty.innerHTML = "<div></div><div><div class='queue-code'>No commands queued</div><div class='queue-reason'>The current plan does not need printer changes.</div></div>";
    commandQueue.appendChild(empty);
  }

  state.queue.forEach((item, index) => {
    const row = document.createElement("label");
    row.className = item.ok ? "queue-row" : "queue-row invalid";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = item.checked;
    checkbox.disabled = !item.ok;
    checkbox.addEventListener("change", () => {
      state.queue[index].checked = checkbox.checked;
      updateQueueBadge();
    });
    const body = document.createElement("div");
    const code = document.createElement("div");
    code.className = "queue-code";
    code.textContent = item.command;
    const reason = document.createElement("div");
    reason.className = "queue-reason";
    reason.textContent = item.ok ? item.rationale : item.error;
    body.append(code, reason);
    row.append(checkbox, body);
    commandQueue.appendChild(row);
  });
  updateQueueBadge();
}

async function runSimulation() {
  setLoopStatus("Planning");
  const payload = {
    scenario: $("scenario").value,
    part_description: $("partDescription").value,
    material: $("material").value,
  };
  const data = await fetchJson("/api/simulate", payload);
  renderFindings(data.result);
  renderQueue(data.result, data.validated_commands);
  logLine(`planned ${data.result.plan.steps.length} step(s) for ${payload.scenario}`);
  setLoopStatus("Plan ready");
}

async function analyzeImages() {
  setLoopStatus("Analyzing");
  const payload = {
    top_image: state.topImage,
    front_image: state.frontImage,
    part_description: $("partDescription").value,
    material: $("material").value,
    scenario: state.topImage || state.frontImage ? "" : $("scenario").value,
  };
  const data = await fetchJson("/api/analyze", payload);
  renderFindings(data.result);
  renderQueue(data.result, data.validated_commands);
  logLine("analysis complete");
  setLoopStatus("Queue ready");
  return data.result;
}

async function connectSerial() {
  if (!("serial" in navigator)) {
    setSerialStatus("No Web Serial", "warn");
    logLine("Use Chrome or Edge on localhost for USB serial.");
    return;
  }
  const baudRate = Number($("baudRate").value);
  state.port = await navigator.serial.requestPort();
  await state.port.open({ baudRate });
  state.writer = state.port.writable.getWriter();
  portBadge.textContent = `${baudRate} baud`;
  setSerialStatus("USB connected", "live");
  logLine(`connected at ${baudRate}`);
  updatePrintControls();
  readSerialLoop();
  setTimeout(() => pollPrinterState().catch((error) => logLine(error.message)), 400);
}

async function disconnectSerial() {
  try {
    state.readLoopActive = false;
    rejectPendingAck("Disconnected");
    if (state.reader) {
      await state.reader.cancel();
      state.reader.releaseLock();
      state.reader = null;
    }
    if (state.writer) {
      state.writer.releaseLock();
      state.writer = null;
    }
    if (state.port) {
      await state.port.close();
      state.port = null;
    }
  } finally {
    portBadge.textContent = "No port";
    setSerialStatus("USB idle", "idle");
    logLine("disconnected");
    updatePrintControls();
  }
}

async function readSerialLoop() {
  const decoder = new TextDecoder();
  state.reader = state.port.readable.getReader();
  state.readLoopActive = true;
  try {
    while (state.readLoopActive) {
      const { value, done } = await state.reader.read();
      if (done) break;
      if (!value) continue;
      state.serialBuffer += decoder.decode(value, { stream: true });
      const lines = state.serialBuffer.split(/\r?\n/);
      state.serialBuffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue;
        logLine(line, "rx");
        handleSerialLine(line);
      }
    }
  } catch (error) {
    logLine(error.message || String(error), "rx");
  }
}

function handleSerialLine(line) {
  parseTemperature(line);
  parsePosition(line);
  parseSdStatus(line);
  if (/^\s*ok\b/i.test(line)) {
    resolvePendingAck(line);
  }
  if (/busy|wait/i.test(line)) {
    setSerialStatus("Printer busy", "warn");
  }
}

function parseTemperature(line) {
  const hotend = line.match(/(?:^|\s)T:([-+]?\d+(?:\.\d+)?)\s*\/\s*([-+]?\d+(?:\.\d+)?)/);
  const bed = line.match(/(?:^|\s)B:([-+]?\d+(?:\.\d+)?)\s*\/\s*([-+]?\d+(?:\.\d+)?)/);
  if (hotend) {
    state.printer.hotend = Number(hotend[1]);
    state.printer.hotendTarget = Number(hotend[2]);
  }
  if (bed) {
    state.printer.bed = Number(bed[1]);
    state.printer.bedTarget = Number(bed[2]);
  }
  if (hotend || bed) updateTelemetry();
}

function parsePosition(line) {
  const axes = {};
  for (const axis of ["X", "Y", "Z", "E"]) {
    const match = line.match(new RegExp(`(?:^|\\s)${axis}:([-+]?\\d+(?:\\.\\d+)?)`, "i"));
    if (match) axes[axis.toLowerCase()] = Number(match[1]);
  }
  if (Object.keys(axes).length) {
    state.printer.position = { ...state.printer.position, ...axes };
    updateTelemetry();
  }
}

function parseSdStatus(line) {
  if (/Not SD printing/i.test(line)) {
    state.printer.sd = { printing: false };
    updateTelemetry();
    return;
  }
  const match = line.match(/SD printing byte\s+(\d+)\s*\/\s*(\d+)/i);
  if (match) {
    const current = Number(match[1]);
    const total = Number(match[2]);
    state.printer.sd = {
      printing: true,
      current,
      total,
      percent: total ? (current / total) * 100 : null,
    };
    updateTelemetry();
  }
}

function updateTelemetry() {
  $("hotendValue").textContent = state.printer.hotend == null ? "--" : `${state.printer.hotend.toFixed(1)} / ${state.printer.hotendTarget.toFixed(0)} C`;
  $("bedValue").textContent = state.printer.bed == null ? "--" : `${state.printer.bed.toFixed(1)} / ${state.printer.bedTarget.toFixed(0)} C`;
  const pos = state.printer.position;
  $("positionValue").textContent = pos.x == null ? "--" : `X${pos.x.toFixed(1)} Y${pos.y.toFixed(1)} Z${pos.z.toFixed(2)}`;
  const sd = state.printer.sd;
  $("sdValue").textContent = sd.printing == null ? "--" : sd.printing ? `${sd.percent?.toFixed(1) || 0}%` : "Idle";
}

async function validateCommands(commands) {
  const data = await fetchJson("/api/validate", { commands });
  const rejected = data.validated_commands.filter((item) => !item.ok);
  if (rejected.length) {
    throw new Error(rejected.map((item) => `${item.command}: ${item.error}`).join("\n"));
  }
  return data.validated_commands.map((item) => item.normalized);
}

function waitForOk(timeoutMs = 18000) {
  if (state.pendingAck) {
    return Promise.reject(new Error("A command is already waiting for printer acknowledgement."));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      state.pendingAck = null;
      reject(new Error("Timed out waiting for printer ok."));
    }, timeoutMs);
    state.pendingAck = { resolve, reject, timer };
  });
}

function resolvePendingAck(line) {
  if (!state.pendingAck) return;
  clearTimeout(state.pendingAck.timer);
  state.pendingAck.resolve(line);
  state.pendingAck = null;
  setSerialStatus("USB connected", "live");
}

function rejectPendingAck(message) {
  if (!state.pendingAck) return;
  clearTimeout(state.pendingAck.timer);
  state.pendingAck.reject(new Error(message));
  state.pendingAck = null;
}

function lineEnding() {
  return $("lineEnding").value.replace("\\r", "\r").replace("\\n", "\n");
}

function longCommandTimeout(command) {
  const head = command.trim().split(/\s+/)[0]?.toUpperCase();
  if (["M109", "M190", "G28", "G29", "M600"].includes(head)) return 30 * 60 * 1000;
  if (["M400"].includes(head)) return 10 * 60 * 1000;
  return 30000;
}

async function writeSerialLine(command) {
  const encoder = new TextEncoder();
  await state.writer.write(encoder.encode(`${command}${lineEnding()}`));
  logLine(command, "tx");
}

async function sendCommand(command, options = {}) {
  if (!state.writer) throw new Error("No serial connection.");
  const [safeCommand] = await validateCommands([command]);
  setSerialStatus("Sending", "warn");
  await writeSerialLine(safeCommand);
  if (options.waitForOk !== false) {
    await waitForOk(options.timeoutMs || longCommandTimeout(safeCommand));
  }
  return safeCommand;
}

async function sendPrintCommand(command) {
  if (!state.writer) throw new Error("No serial connection.");
  setSerialStatus("Printing", "live");
  await writeSerialLine(command);
  await waitForOk(longCommandTimeout(command));
}

async function sendQueue() {
  const commands = state.queue.filter((item) => item.ok && item.checked).map((item) => item.command);
  if (!commands.length) {
    logLine("queue empty");
    return [];
  }
  const safeCommands = await validateCommands(commands);
  for (const command of safeCommands) {
    await sendCommand(command);
    await new Promise((resolve) => setTimeout(resolve, 220));
  }
  setLoopStatus("Corrections sent");
  return safeCommands;
}

async function pollPrinterState() {
  if (!state.writer || state.printJob.streaming) return;
  for (const command of ["M105", "M114", "M27"]) {
    await sendCommand(command, { timeoutMs: 8000 }).catch((error) => logLine(error.message));
    await new Promise((resolve) => setTimeout(resolve, 120));
  }
}

function preparePrintCommand(line) {
  const stripped = line.split(";")[0].trim();
  if (!stripped) return "";
  return stripped;
}

function looksBinary(buffer) {
  const bytes = new Uint8Array(buffer.slice(0, Math.min(buffer.byteLength, 4096)));
  let suspicious = 0;
  for (const byte of bytes) {
    if (byte === 0) return true;
    if (byte < 9 || (byte > 13 && byte < 32)) suspicious += 1;
  }
  return bytes.length > 0 && suspicious / bytes.length > 0.02;
}

function parseLayerMarkers(lines) {
  const markers = [];
  const seenLines = new Set();
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index].trim();
    let layer = null;
    if (/^;LAYER_CHANGE/i.test(line)) {
      layer = markers.length;
    } else {
      const layerMatch = line.match(/^;LAYER:\s*(\d+)/i);
      if (layerMatch) layer = Number(layerMatch[1]);
    }
    if (layer != null && !seenLines.has(index)) {
      seenLines.add(index);
      markers.push({ line: index, layer, z: scanNearbyZ(lines, index) });
    }
  }

  if (markers.length) return markers;

  let lastZ = -Infinity;
  for (let index = 0; index < lines.length; index += 1) {
    const command = preparePrintCommand(lines[index]);
    if (!/^G0|^G1/i.test(command)) continue;
    const zMatch = command.match(/(?:^|\s)Z([-+]?\d+(?:\.\d+)?)/i);
    if (!zMatch) continue;
    const z = Number(zMatch[1]);
    if (z > lastZ + 0.01) {
      markers.push({ line: index, layer: markers.length, z });
      lastZ = z;
    }
  }
  return markers;
}

function scanNearbyZ(lines, index) {
  for (let offset = 0; offset < 8; offset += 1) {
    const line = lines[index + offset]?.trim() || "";
    const commentMatch = line.match(/^;Z:\s*([-+]?\d+(?:\.\d+)?)/i);
    if (commentMatch) return Number(commentMatch[1]);
    const commandMatch = preparePrintCommand(line).match(/(?:^|\s)Z([-+]?\d+(?:\.\d+)?)/i);
    if (commandMatch) return Number(commandMatch[1]);
  }
  return null;
}

function markerForLine(index) {
  return state.printJob.layers.find((marker) => marker.line === index);
}

function shouldInspectLayer(marker) {
  if (!marker || marker.layer == null || marker.layer <= 0) return false;
  const cadence = Number($("inspectEvery").value) || 1;
  return marker.layer % cadence === 0;
}

async function handlePrintFile() {
  const file = $("gcodeFile").files?.[0];
  if (!file) return;
  const lowerName = file.name.toLowerCase();
  const buffer = await file.arrayBuffer();
  const isBgcode = lowerName.endsWith(".bgcode") || looksBinary(buffer);
  const warning = $("fileWarning");
  state.printJob = {
    name: file.name,
    lines: [],
    layers: [],
    lineIndex: 0,
    currentLayer: null,
    streaming: false,
    paused: false,
    stopped: false,
    waitingForReview: false,
    bgcode: isBgcode,
  };

  if (isBgcode) {
    warning.textContent = "BGCODE is binary/compressed, so this app cannot inspect layers or stream commands from it directly. In PrusaSlicer use File > Convert > Binary G-code to G-code, or export regular .gcode by disabling binary G-code for this printer profile. Then upload the .gcode here.";
    setJobStatus("Needs conversion", "warn");
    updatePrintMetrics();
    logLine("BGCODE detected. Convert to ASCII .gcode before monitored streaming.");
    return;
  }

  const text = new TextDecoder("utf-8").decode(buffer);
  state.printJob.lines = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  state.printJob.layers = parseLayerMarkers(state.printJob.lines);
  warning.textContent = state.printJob.layers.length
    ? "Ready for monitored USB streaming. Layer markers were detected."
    : "No slicer layer comments were found. The app will use Z moves as fallback layer markers.";
  setJobStatus("File ready", "live");
  updatePrintMetrics();
  logLine(`loaded ${file.name}: ${state.printJob.lines.length} lines, ${state.printJob.layers.length} layer markers`);
}

function pauseStream() {
  state.printJob.paused = true;
  setJobStatus("Paused", "warn");
  setLoopStatus("Streaming paused");
  logLine("streaming paused after current command");
  updatePrintControls();
}

function resumeStream() {
  state.printJob.paused = false;
  state.printJob.waitingForReview = false;
  setJobStatus(state.printJob.streaming ? "Printing" : "Ready", state.printJob.streaming ? "live" : "idle");
  setLoopStatus("Streaming");
  logLine("streaming resumed");
  updatePrintControls();
}

function stopStream() {
  state.printJob.stopped = true;
  state.printJob.paused = false;
  setJobStatus("Stopping", "warn");
  setLoopStatus("Stopping");
  logLine("streaming stop requested");
  updatePrintControls();
}

async function waitWhilePaused() {
  while (state.printJob.paused && !state.printJob.stopped) {
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
}

async function inspectCurrentLayer(marker) {
  state.printJob.currentLayer = marker.layer;
  updatePrintMetrics();
  setLoopStatus(`Inspecting layer ${marker.layer}`);
  logLine(`layer ${marker.layer} reached${marker.z == null ? "" : ` at Z ${marker.z}`}`);
  await sendPrintCommand("M400");

  if (state.topStream || state.frontStream) {
    captureCameras();
  } else {
    logLine("no live camera stream; using uploaded images or dry-run scenario");
  }

  const result = await analyzeImages();
  const hasDefect = result?.detection?.problems_found;
  const hasCorrections = state.queue.some((item) => item.ok && item.checked);
  if (!hasDefect || !hasCorrections) {
    setLoopStatus(`Layer ${marker.layer} passed`);
    return;
  }

  if ($("autoSendToggle").checked) {
    setLoopStatus(`Correcting layer ${marker.layer}`);
    await sendQueue();
    return;
  }

  if ($("holdOnDefectToggle").checked) {
    state.printJob.paused = true;
    state.printJob.waitingForReview = true;
    setJobStatus("Review needed", "warn");
    setLoopStatus("Waiting for review");
    logLine("corrections queued; review and click Resume to continue");
    await waitWhilePaused();
  }
}

async function startMonitoredPrint() {
  const job = state.printJob;
  if (!state.writer) throw new Error("Connect the Prusa over USB first.");
  if (!job.name) throw new Error("Upload a .gcode file first.");
  if (job.bgcode) throw new Error("BGCODE must be converted to ASCII .gcode for monitored USB streaming.");
  if (!job.lines.length) throw new Error("The selected file has no printable G-code lines.");
  if (job.streaming) return;

  job.streaming = true;
  job.paused = false;
  job.stopped = false;
  setJobStatus("Printing", "live");
  setLoopStatus("Streaming");
  updatePrintControls();
  logLine(`starting monitored print: ${job.name}`);

  try {
    while (job.lineIndex < job.lines.length && !job.stopped) {
      await waitWhilePaused();
      if (job.stopped) break;

      const marker = markerForLine(job.lineIndex);
      if (shouldInspectLayer(marker)) {
        await inspectCurrentLayer(marker);
        await waitWhilePaused();
      }

      const rawLine = job.lines[job.lineIndex];
      job.lineIndex += 1;
      const command = preparePrintCommand(rawLine);
      if (command) {
        await sendPrintCommand(command);
      }

      if (job.lineIndex % 25 === 0 || job.lineIndex === job.lines.length) {
        updatePrintMetrics();
      }
    }

    if (job.stopped) {
      setJobStatus("Stopped", "warn");
      setLoopStatus("Stopped");
    } else {
      setJobStatus("Complete", "safe");
      setLoopStatus("Print complete");
      logLine("monitored print complete");
    }
  } catch (error) {
    job.paused = true;
    setJobStatus("Needs attention", "warn");
    setLoopStatus("Needs attention");
    logLine(error.message || String(error));
  } finally {
    job.streaming = false;
    job.paused = false;
    updatePrintMetrics();
  }
}

function setupImageInput(inputId, previewId, key) {
  const input = $(inputId);
  const preview = $(previewId);
  input.addEventListener("change", () => {
    const file = input.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setImagePreview(previewId, key, String(reader.result));
    };
    reader.readAsDataURL(file);
  });
}

function setImagePreview(previewId, key, dataUrl) {
  state[key] = dataUrl;
  const preview = $(previewId);
  preview.src = dataUrl;
  preview.closest(".drop-zone").classList.add("has-image");
}

async function refreshCameras() {
  if (!navigator.mediaDevices?.enumerateDevices) {
    logLine("camera enumeration is not available in this browser");
    return;
  }
  const devices = await navigator.mediaDevices.enumerateDevices();
  const cameras = devices.filter((device) => device.kind === "videoinput");
  for (const select of [$("topCameraSelect"), $("frontCameraSelect")]) {
    select.innerHTML = "";
    cameras.forEach((camera, index) => {
      const option = document.createElement("option");
      option.value = camera.deviceId;
      option.textContent = camera.label || `Camera ${index + 1}`;
      select.appendChild(option);
    });
  }
  if (cameras[1]) $("frontCameraSelect").value = cameras[1].deviceId;
  logLine(`${cameras.length} camera(s) found`);
}

async function startCameras() {
  if (!navigator.mediaDevices?.getUserMedia) {
    logLine("camera capture is not available in this browser");
    return;
  }
  stopCameras();
  const topId = $("topCameraSelect").value;
  const frontId = $("frontCameraSelect").value;
  state.topStream = await navigator.mediaDevices.getUserMedia({
    video: topId ? { deviceId: { exact: topId } } : true,
    audio: false,
  });
  $("topVideo").srcObject = state.topStream;
  if (frontId && frontId !== topId) {
    state.frontStream = await navigator.mediaDevices.getUserMedia({
      video: { deviceId: { exact: frontId } },
      audio: false,
    });
  } else {
    state.frontStream = state.topStream;
  }
  $("frontVideo").srcObject = state.frontStream;
  await refreshCameras();
  logLine("camera stream active");
}

function stopCameras() {
  for (const stream of [state.topStream, state.frontStream]) {
    if (!stream) continue;
    stream.getTracks().forEach((track) => track.stop());
  }
  state.topStream = null;
  state.frontStream = null;
}

function captureVideo(videoId, previewId, key) {
  const video = $(videoId);
  if (!video.videoWidth || !video.videoHeight) {
    throw new Error("Camera frame is not ready.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const context = canvas.getContext("2d");
  context.drawImage(video, 0, 0, canvas.width, canvas.height);
  setImagePreview(previewId, key, canvas.toDataURL("image/jpeg", 0.9));
}

function captureCameras() {
  captureVideo("topVideo", "topPreview", "topImage");
  captureVideo("frontVideo", "frontPreview", "frontImage");
  logLine("camera frames captured");
}

async function applyCorrections() {
  await sendQueue();
  if (state.printJob.waitingForReview) {
    resumeStream();
  }
}

function bind() {
  $("connectBtn").addEventListener("click", () => connectSerial().catch((error) => logLine(error.message)));
  $("disconnectBtn").addEventListener("click", () => disconnectSerial().catch((error) => logLine(error.message)));
  $("gcodeFile").addEventListener("change", () => handlePrintFile().catch((error) => logLine(error.message)));
  $("startPrintBtn").addEventListener("click", () => startMonitoredPrint().catch((error) => logLine(error.message)));
  $("pauseStreamBtn").addEventListener("click", pauseStream);
  $("resumeStreamBtn").addEventListener("click", resumeStream);
  $("stopStreamBtn").addEventListener("click", stopStream);
  $("simulateBtn").addEventListener("click", () => runSimulation().catch((error) => logLine(error.message)));
  $("analyzeBtn").addEventListener("click", () => analyzeImages().catch((error) => logLine(error.message)));
  $("sendQueueBtn").addEventListener("click", () => sendQueue().catch((error) => logLine(error.message)));
  $("applyResumeBtn").addEventListener("click", () => applyCorrections().catch((error) => logLine(error.message)));
  $("clearQueueBtn").addEventListener("click", () => {
    state.queue = [];
    commandQueue.innerHTML = "";
    updateQueueBadge();
  });
  $("sendManualBtn").addEventListener("click", () => {
    const command = $("manualCommand").value.trim();
    if (command) sendCommand(command).catch((error) => logLine(error.message));
  });
  $("clearTerminalBtn").addEventListener("click", () => {
    terminalLog.textContent = "";
  });
  $("refreshCamerasBtn").addEventListener("click", () => refreshCameras().catch((error) => logLine(error.message)));
  $("startCamerasBtn").addEventListener("click", () => startCameras().catch((error) => logLine(error.message)));
  $("captureCamerasBtn").addEventListener("click", () => {
    try {
      captureCameras();
    } catch (error) {
      logLine(error.message);
    }
  });

  document.querySelectorAll("[data-command]").forEach((button) => {
    button.addEventListener("click", () => sendCommand(button.dataset.command).catch((error) => logLine(error.message)));
  });

  setupImageInput("topImage", "topPreview", "topImage");
  setupImageInput("frontImage", "frontPreview", "frontImage");
}

loadConfig().catch((error) => logLine(error.message));
bind();
refreshCameras().catch(() => {});
runSimulation().catch((error) => logLine(error.message));
updatePrintMetrics();
