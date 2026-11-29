/**
 * Vanilla ES module controller for Voz Urbana 311 (Gemini Live over Cloud Run /ws).
 *
 * Key invariants:
 * - Zero unsafe HTML injection (DOM built strictly via createElement + textContent).
 * - Proper ADK 2.15 output_transcription deduplication: replaces/finalizes the active
 *   bubble when `finished === true` instead of appending onto streamed partial chunks.
 * - Instant (<10 ms) barge-in audio flush on `{ type: "interrupted" }`.
 */

const state = {
  authenticated: false,
  authRequired: true,
  connected: false,
  ws: null,
  captureCtx: null,
  playbackCtx: null,
  captureNode: null,
  silentGain: null,
  playbackNode: null,
  mediaStream: null,
  timerHandle: null,
  remainingSeconds: 300,
  activeBubbles: { user: null, assistant: null },
};

const els = {
  pinOverlay: document.getElementById("pin-overlay"),
  pinForm: document.getElementById("pin-form"),
  pinInput: document.getElementById("pin-input"),
  pinError: document.getElementById("pin-error"),
  pinSubmitBtn: document.getElementById("pin-submit-btn"),
  logoutBtn: document.getElementById("logout-btn"),
  statusBadge: document.getElementById("status-badge"),
  sessionTimer: document.getElementById("session-timer"),
  warningBanner: document.getElementById("warning-banner"),
  micToggleBtn: document.getElementById("mic-toggle-btn"),
  textForm: document.getElementById("text-form"),
  textInput: document.getElementById("text-input"),
  textSendBtn: document.getElementById("text-send-btn"),
  clearTranscriptBtn: document.getElementById("clear-transcript-btn"),
  transcriptList: document.getElementById("transcript-list"),
  cardsList: document.getElementById("cards-list"),
};

function formatClock(totalSeconds) {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = String(Math.floor(safe / 60)).padStart(2, "0");
  const secs = String(safe % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function setStatus(label, variant) {
  els.statusBadge.textContent = label;
  els.statusBadge.className = `status-pill status-${variant}`;
}

function showWarning(message) {
  if (!message) {
    els.warningBanner.textContent = "";
    els.warningBanner.classList.add("hidden");
    return;
  }
  els.warningBanner.textContent = message;
  els.warningBanner.classList.remove("hidden");
}

function setAuthenticatedUI(authenticated, authRequired) {
  state.authenticated = authenticated;
  state.authRequired = authRequired;
  els.pinOverlay.classList.toggle("hidden", authenticated);
  els.logoutBtn.classList.toggle("hidden", !(authenticated && authRequired));
  els.micToggleBtn.disabled = !authenticated;
  if (!authenticated) {
    els.textInput.disabled = true;
    els.textSendBtn.disabled = true;
  }
}

function clearEmptyPlaceholder(container) {
  const empty = container.querySelector(".empty-state");
  if (empty) {
    empty.remove();
  }
}

/**
 * Updates or finalizes the active transcript bubble for `role` ("user" | "assistant").
 * On `finished === true`, replaces the active bubble's text in place and finalizes it,
 * preventing ADK 2.15 consolidated-event transcript duplication.
 */
export function applyTranscriptUpdate(role, text, finished) {
  if (!text) return;
  const normalizedRole = role === "user" ? "user" : "assistant";
  clearEmptyPlaceholder(els.transcriptList);

  let bubble = state.activeBubbles[normalizedRole];
  if (!bubble) {
    bubble = document.createElement("article");
    bubble.className = `bubble bubble-${normalizedRole}`;

    const meta = document.createElement("span");
    meta.className = "bubble-role";
    meta.textContent = normalizedRole === "user" ? "Ciudadano" : "Asistente 311";

    const body = document.createElement("p");
    body.className = "bubble-text";

    bubble.appendChild(meta);
    bubble.appendChild(body);
    els.transcriptList.appendChild(bubble);
    state.activeBubbles[normalizedRole] = bubble;
  }

  const bodyEl = bubble.querySelector(".bubble-text");
  // Replace active turn text directly (never concatenate finished=true onto partials).
  bodyEl.textContent = text;
  bubble.classList.toggle("bubble-final", Boolean(finished));

  if (finished) {
    state.activeBubbles[normalizedRole] = null;
  }
  els.transcriptList.scrollTop = els.transcriptList.scrollHeight;
}

function addCardRow(dl, label, value) {
  if (value === undefined || value === null || value === "") return;
  const dt = document.createElement("dt");
  dt.textContent = label;
  const dd = document.createElement("dd");
  dd.textContent = Array.isArray(value) ? value.join(", ") : String(value);
  dl.appendChild(dt);
  dl.appendChild(dd);
}

function renderToolCallNotice(toolName) {
  clearEmptyPlaceholder(els.cardsList);
  const existing = els.cardsList.querySelector(".card-pending");
  if (existing) existing.remove();

  const card = document.createElement("article");
  card.className = "protocol-card card-pending";
  const title = document.createElement("h3");
  title.textContent = "Consultando servicio 311...";
  const detail = document.createElement("p");
  detail.textContent = `Herramienta activa: ${toolName}`;
  card.appendChild(title);
  card.appendChild(detail);
  els.cardsList.prepend(card);
}

function renderProtocolCard(msg) {
  clearEmptyPlaceholder(els.cardsList);
  const pending = els.cardsList.querySelector(".card-pending");
  if (pending) pending.remove();

  const data = msg.data || {};
  const cardType = msg.card_type || "tool_result";
  const card = document.createElement("article");
  card.className = `protocol-card card-${cardType}`;

  const header = document.createElement("div");
  header.className = "card-header";
  const title = document.createElement("h3");
  const badge = document.createElement("span");
  badge.className = "card-badge";

  const dl = document.createElement("dl");
  dl.className = "card-details";

  if (cardType === "incident_receipt") {
    title.textContent = `Comprobante ${data.codigo_incidencia || "INC"}`;
    badge.textContent = data.prioridad || "Registrado";
    addCardRow(dl, "Código", data.codigo_incidencia);
    addCardRow(dl, "Categoría", data.categoria);
    addCardRow(dl, "Sector", data.sector);
    addCardRow(dl, "Referencia pública", data.referencia_ubicacion);
    addCardRow(dl, "Plazo SLA", data.plazo_sla_descripcion);
    addCardRow(dl, "Referencia ciudadana", data.referencia_ciudadano);
  } else if (cardType === "ticket_status") {
    title.textContent = `Seguimiento ${data.id_incidencia || "URB"}`;
    badge.textContent = data.estado_incidencia || "En curso";
    addCardRow(dl, "Categoría", data.categoria);
    addCardRow(dl, "Sector", data.sector);
    addCardRow(dl, "Ubicación", data.referencia_ubicacion);
    addCardRow(dl, "Cuadrilla", data.cuadrilla_asignada);
    addCardRow(dl, "Resolución estimada", data.fecha_estimada_resolucion);
    addCardRow(dl, "Siguiente paso", data.siguiente_paso);
  } else if (cardType === "waste_schedule") {
    title.textContent = `Recolección · ${data.sector || ""}`;
    badge.textContent = "Calendario";
    const dom = data.residuos_domiciliarios || {};
    const rec = data.reciclables || {};
    const vol = data.voluminosos_y_poda || {};
    addCardRow(dl, "Domiciliarios", `${(dom.dias || []).join(", ")} (${dom.horario || ""})`);
    addCardRow(dl, "Reciclables", `${(rec.dias || []).join(", ")} (${rec.horario || ""})`);
    addCardRow(dl, "Voluminosos y poda", `${(vol.dias || []).join(", ")} (${vol.horario || ""})`);
    addCardRow(dl, "Punto Verde", data.punto_verde_referencia);
  } else if (cardType === "sla_catalog") {
    title.textContent = "Catálogo 311 y Plazos SLA";
    badge.textContent = `${data.total_categorias || 0} categorías`;
    for (const item of data.categorias || []) {
      addCardRow(
        dl,
        item.categoria,
        `Prioridad ${item.prioridad} · ${item.plazo_sla_descripcion}`
      );
    }
  } else {
    title.textContent = data.codigo_error || "Aviso del servicio";
    badge.textContent = "Atención";
    addCardRow(dl, "Detalle", data.mensaje || "No se pudo completar la consulta.");
    if (Array.isArray(data.sectores_disponibles)) {
      addCardRow(dl, "Sectores válidos", data.sectores_disponibles);
    }
    if (Array.isArray(data.categorias_disponibles)) {
      addCardRow(dl, "Categorías válidas", data.categorias_disponibles);
    }
  }

  header.appendChild(title);
  header.appendChild(badge);
  card.appendChild(header);
  card.appendChild(dl);
  els.cardsList.prepend(card);
}

function flushPlaybackAudio() {
  if (state.playbackNode) {
    state.playbackNode.port.postMessage({ type: "flush" });
  }
}

function startCountdown(seconds) {
  stopCountdown();
  state.remainingSeconds = seconds;
  els.sessionTimer.textContent = formatClock(state.remainingSeconds);
  state.timerHandle = window.setInterval(() => {
    state.remainingSeconds = Math.max(0, state.remainingSeconds - 1);
    els.sessionTimer.textContent = formatClock(state.remainingSeconds);
  }, 1000);
}

function stopCountdown() {
  if (state.timerHandle !== null) {
    window.clearInterval(state.timerHandle);
    state.timerHandle = null;
  }
}

async function teardownAudio() {
  if (state.captureNode) {
    state.captureNode.disconnect();
    state.captureNode = null;
  }
  if (state.silentGain) {
    state.silentGain.disconnect();
    state.silentGain = null;
  }
  if (state.playbackNode) {
    flushPlaybackAudio();
    state.playbackNode.disconnect();
    state.playbackNode = null;
  }
  if (state.mediaStream) {
    for (const track of state.mediaStream.getTracks()) {
      track.stop();
    }
    state.mediaStream = null;
  }
  if (state.captureCtx) {
    await state.captureCtx.close().catch(() => {});
    state.captureCtx = null;
  }
  if (state.playbackCtx) {
    await state.playbackCtx.close().catch(() => {});
    state.playbackCtx = null;
  }
}

async function disconnectSession(sendCloseFrame = true) {
  stopCountdown();
  const ws = state.ws;
  state.ws = null;
  state.connected = false;
  state.activeBubbles = { user: null, assistant: null };

  if (ws && ws.readyState === WebSocket.OPEN) {
    if (sendCloseFrame) {
      try {
        ws.send(JSON.stringify({ type: "close" }));
      } catch (_err) {
        // Ignore close-race errors.
      }
    }
    ws.close(1000, "client_closed");
  }

  await teardownAudio();
  els.micToggleBtn.textContent = "Conectar micrófono";
  els.micToggleBtn.classList.remove("btn-danger");
  els.micToggleBtn.classList.add("btn-primary");
  els.textInput.disabled = true;
  els.textSendBtn.disabled = true;
  setStatus("Desconectado", "idle");
}

async function initAudioPipelines(ws) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });
  state.mediaStream = stream;

  const captureCtx = new AudioContext();
  state.captureCtx = captureCtx;
  await captureCtx.audioWorklet.addModule("/static/pcm-capture-worklet.js");
  const source = captureCtx.createMediaStreamSource(stream);
  const captureNode = new AudioWorkletNode(captureCtx, "pcm-capture-processor");
  const silentGain = captureCtx.createGain();
  silentGain.gain.value = 0;
  captureNode.port.onmessage = (event) => {
    if (ws.readyState === WebSocket.OPEN && event.data instanceof ArrayBuffer) {
      ws.send(event.data);
    }
  };
  source.connect(captureNode);
  captureNode.connect(silentGain);
  silentGain.connect(captureCtx.destination);
  if (captureCtx.state === "suspended") {
    await captureCtx.resume();
  }
  state.captureNode = captureNode;
  state.silentGain = silentGain;

  const playbackCtx = new AudioContext({ sampleRate: 24000 });
  state.playbackCtx = playbackCtx;
  await playbackCtx.audioWorklet.addModule("/static/pcm-playback-worklet.js");
  const playbackNode = new AudioWorkletNode(playbackCtx, "pcm-playback-processor");
  playbackNode.connect(playbackCtx.destination);
  if (playbackCtx.state === "suspended") {
    await playbackCtx.resume();
  }
  state.playbackNode = playbackNode;
}

async function connectSession() {
  if (state.connected || !state.authenticated) return;
  showWarning("");
  setStatus("Conectando...", "connecting");

  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
  ws.binaryType = "arraybuffer";
  state.ws = ws;

  ws.onopen = async () => {
    try {
      await initAudioPipelines(ws);
      state.connected = true;
      els.micToggleBtn.textContent = "Finalizar llamada";
      els.micToggleBtn.classList.remove("btn-primary");
      els.micToggleBtn.classList.add("btn-danger");
      els.textInput.disabled = false;
      els.textSendBtn.disabled = false;
      setStatus("Escuchando", "listening");
    } catch (_err) {
      showWarning("No se pudo acceder al micrófono. Revisa los permisos del navegador.");
      await disconnectSession(true);
    }
  };

  ws.onmessage = (event) => {
    if (event.data instanceof ArrayBuffer) {
      setStatus("Hablando", "speaking");
      if (state.playbackNode) {
        state.playbackNode.port.postMessage(event.data, [event.data]);
      }
      return;
    }

    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (_err) {
      return;
    }

    if (msg.type === "session_ready") {
      startCountdown(msg.max_seconds || 300);
    } else if (msg.type === "transcript") {
      applyTranscriptUpdate(msg.role, msg.text, Boolean(msg.finished));
    } else if (msg.type === "interrupted") {
      // Immediate barge-in clear (<10 ms) in AudioWorklet ring buffer.
      flushPlaybackAudio();
      state.activeBubbles.assistant = null;
      setStatus("Interrumpido", "interrupted");
    } else if (msg.type === "turn_complete") {
      state.activeBubbles.assistant = null;
      setStatus("Escuchando", "listening");
    } else if (msg.type === "tool_call") {
      renderToolCallNotice(msg.name || "herramienta");
    } else if (msg.type === "tool_result") {
      renderProtocolCard(msg);
    } else if (msg.type === "session_warning") {
      showWarning(
        `La sesión de demostración finalizará en ${msg.seconds_remaining || 30} segundos.`
      );
    } else if (msg.type === "session_ended") {
      const reasonMap = {
        max_duration: "Se alcanzó el límite máximo de 5 minutos por sesión de demostración.",
        idle_timeout: "Sesión cerrada por inactividad (60 segundos sin actividad).",
        client_closed: "Sesión finalizada.",
      };
      showWarning(reasonMap[msg.reason] || "La sesión de voz finalizó.");
      disconnectSession(false);
    } else if (msg.type === "error") {
      showWarning(msg.message || "Error en la sesión de voz.");
    }
  };

  ws.onclose = (event) => {
    if (event.code === 1008) {
      showWarning("Sesión expirada o no autorizada. Ingresa nuevamente el PIN.");
      setAuthenticatedUI(false, true);
    } else if (event.code === 1013) {
      showWarning("El servidor está atendiendo el máximo de llamadas simultáneas. Intenta en unos segundos.");
    }
    if (state.ws === ws) {
      disconnectSession(false);
    }
  };
}

async function checkAuthStatus() {
  try {
    const resp = await fetch("/api/auth/status", { credentials: "same-origin" });
    const data = await resp.json();
    els.sessionTimer.textContent = formatClock(data.max_session_seconds || 300);
    setAuthenticatedUI(Boolean(data.authenticated), Boolean(data.auth_required));
  } catch (_err) {
    setAuthenticatedUI(false, true);
  }
}

els.pinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  els.pinError.classList.add("hidden");
  els.pinSubmitBtn.disabled = true;

  try {
    const resp = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ pin: els.pinInput.value }),
    });
    const data = await resp.json();
    if (resp.ok && data.authenticated) {
      els.pinInput.value = "";
      setAuthenticatedUI(true, Boolean(data.auth_required));
    } else {
      els.pinError.textContent = data.detail || "No se pudo validar el PIN.";
      els.pinError.classList.remove("hidden");
    }
  } catch (_err) {
    els.pinError.textContent = "Error de conexión al validar el PIN.";
    els.pinError.classList.remove("hidden");
  } finally {
    els.pinSubmitBtn.disabled = false;
  }
});

els.logoutBtn.addEventListener("click", async () => {
  await disconnectSession(true);
  await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
  setAuthenticatedUI(false, true);
});

els.micToggleBtn.addEventListener("click", async () => {
  if (state.connected) {
    await disconnectSession(true);
  } else {
    await connectSession();
  }
});

els.textForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = els.textInput.value.trim();
  if (!text || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
  applyTranscriptUpdate("user", text, true);
  state.ws.send(JSON.stringify({ type: "text", text }));
  els.textInput.value = "";
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const promptText = chip.getAttribute("data-prompt") || "";
    if (!promptText) return;
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      applyTranscriptUpdate("user", promptText, true);
      state.ws.send(JSON.stringify({ type: "text", text: promptText }));
    } else {
      els.textInput.value = promptText;
    }
  });
});

els.clearTranscriptBtn.addEventListener("click", () => {
  state.activeBubbles = { user: null, assistant: null };
  els.transcriptList.textContent = "";
  const p = document.createElement("p");
  p.className = "empty-state";
  p.textContent = "Transcripción limpia. Habla o escribe para continuar.";
  els.transcriptList.appendChild(p);
});

checkAuthStatus();
