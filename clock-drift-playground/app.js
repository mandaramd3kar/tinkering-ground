const TICK_MS = 900;
const INTER_CHAIN_TICKS = 9;

const NODE_DEFS = [
  { id: 0, name: "API", initClockMs: -1800, color: "#58a6ff" },
  { id: 1, name: "Processor", initClockMs: 150, color: "#3fb950" },
  { id: 2, name: "Database", initClockMs: 1700, color: "#bc8cff" }
];

const DRIFT_PROFILES = [
  { baseScale: 1, wobbleScale: 0.18, wobblePhase: 0 },
  { baseScale: 0.04, wobbleScale: 0.08, wobblePhase: 1.7 },
  { baseScale: -1, wobbleScale: 0.18, wobblePhase: 3.1 }
];

const DEFAULT_NODE_OFFSETS = NODE_DEFS.map((node) => node.initClockMs);

const canvas = document.getElementById("timeline-canvas");
const ctx = canvas.getContext("2d");
const driftSlider = document.getElementById("drift-slider");
const latencySlider = document.getElementById("latency-slider");
const ntpToggle = document.getElementById("ntp-toggle");
const pauseButton = document.getElementById("pause-button");
const pauseIcon = document.getElementById("pause-icon");
const logicalButton = document.getElementById("logical-button");
const resetButton = document.getElementById("reset-button");
const driftValue = document.getElementById("drift-value");
const latencyValue = document.getElementById("latency-value");
const offsetList = document.getElementById("offset-list");
const modeBadge = document.getElementById("mode-badge");

const state = {
  tick: 0,
  paused: false,
  timerId: null,
  nextChainId: 1,
  nodes: [],
  currentChain: null,
  chainLog: [],
  idleCountdown: 4,
  logicalMode: false,
  settings: {
    driftLimit: Number(driftSlider.value),
    latencyMs: Number(latencySlider.value),
    ntpEnabled: false,
    nodeOffsets: [...DEFAULT_NODE_OFFSETS]
  }
};

function tickNowMs() {
  return state.tick * TICK_MS;
}

function formatSignedMs(value) {
  const rounded = Math.round(value);
  return `${rounded >= 0 ? "+" : ""}${rounded} ms`;
}

function formatClockMs(value) {
  const sign = value < 0 ? "-" : "";
  const total = Math.abs(Math.round(value));
  const minutes = Math.floor(total / 60000);
  const seconds = Math.floor((total % 60000) / 1000);
  const millis = total % 1000;
  return `${sign}${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}:${String(millis).padStart(3, "0")}`;
}

function createNodes() {
  return NODE_DEFS.map((node, index) => ({
    id: node.id,
    name: node.name,
    color: node.color,
    clockMs: state.settings.nodeOffsets[index],
    driftMsPerSec: 0,
    lamport: 0
  }));
}

function syncSettings() {
  state.settings.driftLimit = Number(driftSlider.value);
  state.settings.latencyMs = Number(latencySlider.value);
  state.settings.ntpEnabled = ntpToggle.checked;
  driftValue.textContent = `${state.settings.driftLimit} ms/sec`;
  latencyValue.textContent = `${state.settings.latencyMs} ms`;
}

function updateModeBadge() {
  modeBadge.textContent = state.logicalMode ? "Logical (Lamport)" : "Wall Clock";
  modeBadge.className = `mode-badge${state.logicalMode ? " mode-badge--logical" : ""}`;
  logicalButton.classList.toggle("active", state.logicalMode);
}

function updatePauseButton() {
  const nextAction = state.paused ? "Resume" : "Pause";
  pauseButton.setAttribute("aria-label", `${nextAction} simulation`);
  pauseButton.setAttribute("title", `${nextAction} simulation`);
  pauseButton.classList.toggle("active", state.paused);
  pauseIcon.className = `transport-icon transport-icon--${state.paused ? "play" : "pause"}`;
}

function initializeOffsetControls() {
  offsetList.innerHTML = "";

  NODE_DEFS.forEach((node, index) => {
    const card = document.createElement("label");
    card.className = "offset-card";
    card.setAttribute("for", `offset-slider-${node.id}`);
    card.innerHTML = `
      <div class="offset-card-top">
        <span class="offset-name" style="color:${node.color}">${node.name}</span>
        <strong>${formatSignedMs(state.settings.nodeOffsets[index])}</strong>
      </div>
      <input
        id="offset-slider-${node.id}"
        type="range"
        min="-2000"
        max="2000"
        step="50"
        value="${state.settings.nodeOffsets[index]}"
      >
    `;

    const slider = card.querySelector("input");
    const value = card.querySelector("strong");

    slider.addEventListener("input", () => {
      state.settings.nodeOffsets[index] = Number(slider.value);
      value.textContent = formatSignedMs(state.settings.nodeOffsets[index]);
    });

    offsetList.appendChild(card);
  });
}

function updateDrift() {
  const base = state.settings.driftLimit;

  state.nodes.forEach((node, index) => {
    const profile = DRIFT_PROFILES[index];
    const wobble = Math.sin(state.tick * 0.55 + profile.wobblePhase) * base * profile.wobbleScale;
    node.driftMsPerSec = base * profile.baseScale + wobble;
    node.clockMs += TICK_MS * (1 + node.driftMsPerSec / 1000);

    if (state.settings.ntpEnabled) {
      node.clockMs += (tickNowMs() - node.clockMs) * 0.15;
    }
  });
}

function latencyFor(sourceId, destId) {
  const base = state.settings.latencyMs;
  const bias = [
    [0, 350, 850],
    [520, 0, 250],
    [300, 700, 0]
  ];
  return base + bias[sourceId][destId];
}

function createHop(sourceId, destId, chainId, label) {
  const source = state.nodes[sourceId];
  source.lamport += 1;

  const latencyMs = latencyFor(sourceId, destId);

  return {
    chainId,
    label,
    sourceId,
    destId,
    latencyMs,
    sendTick: state.tick,
    sendRealMs: tickNowMs(),
    sendWallMs: source.clockMs,
    sendLamport: source.lamport,
    startRealMs: performance.now(),
    arriveTick: state.tick + Math.max(1, Math.round(latencyMs / TICK_MS)),
    arriveSimMs: tickNowMs() + latencyMs,
    arriveWallMs: null,
    arriveLamport: null,
    arrived: false,
    causalityBreak: false
  };
}

function startChain() {
  state.currentChain = {
    id: state.nextChainId++,
    hops: [createHop(0, 1, state.nextChainId - 1, "API request")]
  };
}

function processCurrentChain() {
  if (!state.currentChain) {
    return;
  }

  const activeHop = state.currentChain.hops.find((hop) => !hop.arrived);
  if (!activeHop || activeHop.arriveTick > state.tick) {
    return;
  }

  const dest = state.nodes[activeHop.destId];
  dest.lamport = Math.max(dest.lamport, activeHop.sendLamport) + 1;
  activeHop.arriveWallMs = dest.clockMs;
  activeHop.arriveLamport = dest.lamport;
  activeHop.arrived = true;
  activeHop.causalityBreak = activeHop.arriveWallMs < activeHop.sendWallMs;

  if (activeHop.destId === 1) {
    state.currentChain.hops.push(createHop(1, 2, state.currentChain.id, "Processor request"));
    return;
  }

  state.chainLog.unshift(state.currentChain);
  if (state.chainLog.length > 8) {
    state.chainLog.pop();
  }
  state.currentChain = null;
  state.idleCountdown = INTER_CHAIN_TICKS;
}

function advance() {
  state.tick += 1;
  updateDrift();

  if (state.currentChain) {
    processCurrentChain();
  } else {
    state.idleCountdown -= 1;
    if (state.idleCountdown <= 0) {
      startChain();
    }
  }
}

function resetSimulation() {
  state.tick = 0;
  state.nextChainId = 1;
  state.nodes = createNodes();
  state.currentChain = null;
  state.chainLog = [];
  state.idleCountdown = 4;
}

function resizeCanvas() {
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;

  if (!width || !height) {
    return;
  }

  canvas.width = Math.floor(width * dpr);
  canvas.height = Math.floor(height * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

function bezierPoint(t, p0, p1, p2, p3) {
  const mt = 1 - t;
  return (mt * mt * mt * p0)
    + (3 * mt * mt * t * p1)
    + (3 * mt * t * t * p2)
    + (t * t * t * p3);
}

function drawLedClock(x, y, value, width = 122, height = 30) {
  ctx.save();
  ctx.fillStyle = "rgba(6, 14, 24, 0.94)";
  ctx.strokeStyle = "rgba(88, 166, 255, 0.18)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.roundRect(x, y, width, height, 7);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = "rgba(66, 153, 225, 0.08)";
  ctx.beginPath();
  ctx.roundRect(x + 4, y + 4, width - 8, height - 8, 4);
  ctx.fill();

  ctx.shadowColor = "rgba(64, 220, 255, 0.5)";
  ctx.shadowBlur = 10;
  ctx.fillStyle = "#8ae8ff";
  ctx.font = "700 18px 'Courier New', monospace";
  ctx.textAlign = "left";
  ctx.fillText(value, x + 9, y + 20);
  ctx.restore();
}

function drawHop(hop, headerOffset, laneHeight, startX, arriveX, sourceLaneY, realNow) {
  const destNode = state.nodes[hop.destId];
  const destLaneY = headerOffset + laneHeight * hop.destId + laneHeight / 2;
  const cpX1 = startX + (arriveX - startX) * 0.45;
  const cpY1 = sourceLaneY;
  const cpX2 = startX + (arriveX - startX) * 0.55;
  const cpY2 = destLaneY;

  const lineColor = hop.arrived && hop.causalityBreak
    ? "#f85149"
    : hop.arrived
      ? `${destNode.color}99`
      : "#30363d";

  ctx.strokeStyle = lineColor;
  ctx.lineWidth = hop.arrived && hop.causalityBreak ? 2.5 : 1.5;
  ctx.setLineDash(hop.arrived ? [] : [5, 5]);
  ctx.beginPath();
  ctx.moveTo(startX, sourceLaneY);
  ctx.bezierCurveTo(cpX1, cpY1, cpX2, cpY2, arriveX, destLaneY);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = state.nodes[hop.sourceId].color;
  ctx.beginPath();
  ctx.arc(startX, sourceLaneY, 9, 0, Math.PI * 2);
  ctx.fill();

  ctx.font = "700 15px Consolas, monospace";
  ctx.fillStyle = state.nodes[hop.sourceId].color;
  ctx.textAlign = "center";
  ctx.fillText(formatClockMs(hop.sendWallMs), startX, sourceLaneY - 22);

  if (state.logicalMode) {
    ctx.fillStyle = "#f0883e";
    ctx.font = "13px Consolas, monospace";
    ctx.fillText(`L:${hop.sendLamport}`, startX, sourceLaneY - 8);
  }

  ctx.fillStyle = "rgba(125,133,144,0.9)";
  ctx.font = "600 13px 'Segoe UI', sans-serif";
  ctx.fillText(hop.label, (startX + arriveX) / 2, Math.min(sourceLaneY, destLaneY) - 18);

  if (hop.arrived) {
    if (hop.causalityBreak) {
      const glow = ctx.createRadialGradient(arriveX, destLaneY, 0, arriveX, destLaneY, 28);
      glow.addColorStop(0, "rgba(248,81,73,0.28)");
      glow.addColorStop(1, "rgba(248,81,73,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(arriveX, destLaneY, 28, 0, Math.PI * 2);
      ctx.fill();
    }

    const dotColor = hop.causalityBreak ? "#f85149" : destNode.color;
    ctx.fillStyle = dotColor;
    ctx.beginPath();
    ctx.arc(arriveX, destLaneY, 9, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = dotColor;
    ctx.font = "700 15px Consolas, monospace";
    ctx.fillText(formatClockMs(hop.arriveWallMs), arriveX, destLaneY - 22);

    if (state.logicalMode) {
      ctx.fillStyle = "#f0883e";
      ctx.font = "13px Consolas, monospace";
      ctx.fillText(`L:${hop.arriveLamport}`, arriveX, destLaneY - 8);
    }

    if (hop.causalityBreak && !state.logicalMode) {
      ctx.fillStyle = "#f85149";
      ctx.font = "700 13px 'Segoe UI', sans-serif";
      ctx.fillText("receive < send", arriveX, destLaneY + 26);
    }
    return;
  }

  const elapsed = realNow - hop.startRealMs;
  const totalMs = hop.arriveSimMs - hop.sendRealMs;
  const t = Math.min(0.95, elapsed / totalMs);
  const dotX = bezierPoint(t, startX, cpX1, cpX2, arriveX);
  const dotY = bezierPoint(t, sourceLaneY, cpY1, cpY2, destLaneY);
  const glow = ctx.createRadialGradient(dotX, dotY, 0, dotX, dotY, 12);

  glow.addColorStop(0, "rgba(34,211,238,0.55)");
  glow.addColorStop(1, "rgba(34,211,238,0)");

  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(dotX, dotY, 12, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "#22d3ee";
  ctx.beginPath();
  ctx.arc(dotX, dotY, 5, 0, Math.PI * 2);
  ctx.fill();
}

function renderCanvas() {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;

  if (!width || !height) {
    return;
  }

  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#0d1117";
  ctx.fillRect(0, 0, width, height);

  const headerOffset = 12;
  const laneHeight = (height - headerOffset - 18) / 3;
  const nodeX = 180;
  const sendX = nodeX + 68;
  const plotEnd = width - 54;
  const plotWidth = plotEnd - sendX;
  const hopEndpoints = [
    sendX + plotWidth * 0.34,
    sendX + plotWidth * 0.78
  ];

  state.nodes.forEach((node, index) => {
    const laneTop = headerOffset + laneHeight * index;
    const centerY = laneTop + laneHeight / 2;

    if (index % 2 === 0) {
      ctx.fillStyle = "rgba(255,255,255,0.012)";
      ctx.fillRect(0, laneTop, width, laneHeight);
    }

    if (index > 0) {
      ctx.strokeStyle = "#1c2128";
      ctx.lineWidth = 1;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(0, laneTop);
      ctx.lineTo(width, laneTop);
      ctx.stroke();
    }

    ctx.strokeStyle = "#21262d";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 6]);
    ctx.beginPath();
    ctx.moveTo(nodeX + 18, centerY);
    ctx.lineTo(plotEnd, centerY);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = `${node.color}30`;
    ctx.beginPath();
    ctx.arc(nodeX, centerY, 18, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = node.color;
    ctx.beginPath();
    ctx.arc(nodeX, centerY, 10, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = node.color;
    ctx.font = "700 17px 'Segoe UI', sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(node.name, 20, centerY - 16);

    drawLedClock(20, centerY - 2, formatClockMs(node.clockMs), 128, 32);

    ctx.fillStyle = "#6e7681";
    ctx.font = "13px Consolas, monospace";
    ctx.fillText(`${node.driftMsPerSec >= 0 ? "+" : ""}${node.driftMsPerSec.toFixed(1)} ms/s`, 20, centerY + 40);

    if (state.logicalMode) {
      ctx.fillStyle = "#f0883e";
      ctx.fillText(`L:${node.lamport}`, 20, centerY + 58);
    }
  });

  ctx.textAlign = "left";

  const chain = state.currentChain || state.chainLog[0];
  if (!chain) {
    return;
  }

  const realNow = performance.now();

  chain.hops.forEach((hop, index) => {
    const sourceLaneY = headerOffset + laneHeight * hop.sourceId + laneHeight / 2;
    const startX = index === 0 ? sendX : hopEndpoints[index - 1];
    const arriveX = hopEndpoints[index] ?? (startX + plotWidth * 0.22);
    drawHop(hop, headerOffset, laneHeight, startX, arriveX, sourceLaneY, realNow);
  });

  ctx.textAlign = "right";
  ctx.fillStyle = "rgba(125,133,144,0.72)";
  ctx.font = "600 13px 'Segoe UI', sans-serif";
  ctx.fillText(`chain #${chain.id}`, width - 28, height - 18);

  ctx.textAlign = "left";
  ctx.fillStyle = "rgba(125,133,144,0.72)";
  ctx.fillText("API -> Processor -> Database", 20, height - 18);
}

function rafLoop() {
  renderCanvas();
  requestAnimationFrame(rafLoop);
}

function startLoop() {
  clearInterval(state.timerId);
  state.timerId = setInterval(() => {
    if (!state.paused) {
      advance();
    }
  }, TICK_MS);
}

driftSlider.addEventListener("input", syncSettings);
latencySlider.addEventListener("input", syncSettings);
ntpToggle.addEventListener("change", syncSettings);

pauseButton.addEventListener("click", () => {
  state.paused = !state.paused;
  updatePauseButton();
});

logicalButton.addEventListener("click", () => {
  state.logicalMode = !state.logicalMode;
  updateModeBadge();
});

resetButton.addEventListener("click", resetSimulation);

window.addEventListener("resize", () => {
  resizeCanvas();
});

syncSettings();
updateModeBadge();
updatePauseButton();
initializeOffsetControls();
requestAnimationFrame(() => {
  resizeCanvas();
  renderCanvas();
});
resetSimulation();
startLoop();
requestAnimationFrame(rafLoop);
