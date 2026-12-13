const GAUGE_CIRC = 2 * Math.PI * 48; // 301.59
const i18n = window.MCC_I18N;
const t = (k) => i18n.t(k);
let activeTab = "dashboard";
let rgbState = null;
let inFlightRgbWrites = 0;
let isPointerPainting = false;
let pendingBarLeds = null;
let lastPaintHadModeSwitch = false;

async function postRgbConfig(patch) {
  inFlightRgbWrites += 1;
  try {
    const next = await apiPost("/api/rgb/config", patch);
    if (inFlightRgbWrites === 1 && !isPointerPainting && barPaintTimer === null) {
      rgbState = next;
    }
    return next;
  } finally {
    inFlightRgbWrites = Math.max(0, inFlightRgbWrites - 1);
  }
}

async function apiGet(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return res.json();
}

async function apiPost(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return res.json();
}

function setGauge(elId, pct) {
  const el = document.getElementById(elId);
  if (!el) return;
  const clamped = Math.max(0, Math.min(100, pct || 0));
  el.style.strokeDashoffset = (GAUGE_CIRC * (1 - clamped / 100)).toFixed(2);
}

function setTempChip(elId, tempC) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = `${Math.round(tempC)} °C`;
  el.classList.remove("hot", "warm");
  if (tempC >= 82) el.classList.add("hot");
  else if (tempC >= 68) el.classList.add("warm");
}

function setThemeFromProfile(profileId) {
  let mode = "cool";
  if (profileId === "custom_silent_profile") mode = "silent";
  else if (profileId === "custom_freezy_profile") mode = "freezy";
  document.documentElement.setAttribute("data-mode", mode);
}

/* ---------------- NAVIGATION ---------------- */
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    activeTab = btn.dataset.tab;
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${activeTab}`);
    });
    if (activeTab === "rgb") refreshRgbState(false);
  });
});

/* ---------------- TELEMETRY ---------------- */
function drawTelemetryChart(history) {
  const canvas = document.getElementById("telemetry-chart");
  if (!canvas || !history || history.length === 0) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Grid lines
  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.lineWidth = 1;
  ctx.fillStyle = "rgba(139,153,170,0.65)";
  ctx.font = "11px JetBrains Mono, monospace";
  for (const val of [25, 50, 75, 100]) {
    const y = h - 18 - ((val / 105) * (h - 32));
    ctx.beginPath();
    ctx.moveTo(32, y);
    ctx.lineTo(w - 8, y);
    ctx.stroke();
    ctx.fillText(String(val), 4, y + 4);
  }

  const series = [
    { key: "cpu_temp", color: "#00e676", width: 2.2 },
    { key: "gpu_temp", color: "#ff5252", width: 2.2 },
    { key: "cpu_util", color: "#40c4ff", width: 1.6 },
    { key: "gpu_util", color: "#ffd740", width: 1.6 },
  ];

  const ptsCount = Math.max(history.length - 1, 1);
  for (const s of series) {
    ctx.beginPath();
    ctx.strokeStyle = s.color;
    ctx.lineWidth = s.width;
    history.forEach((pt, idx) => {
      const x = 32 + (idx / ptsCount) * (w - 42);
      const y = h - 18 - ((Math.min(105, pt[s.key] || 0) / 105) * (h - 32));
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
}

function renderCores(cores) {
  const grid = document.getElementById("cores-grid");
  if (!grid || !cores) return;
  if (grid.children.length !== cores.length) {
    grid.innerHTML = cores
      .map(
        (_, i) => `
      <div class="core-pill">
        <div class="core-pill-top"><span>C${i}</span><strong>0%</strong></div>
        <div class="core-bar"><span></span></div>
      </div>`
      )
      .join("");
  }
  cores.forEach((pct, i) => {
    const pill = grid.children[i];
    if (!pill) return;
    pill.querySelector("strong").textContent = `${Math.round(pct)}%`;
    pill.querySelector(".core-bar > span").style.width = `${pct}%`;
  });
}

function renderNvmes(storage) {
  const container = document.getElementById("nvme-cards-container");
  if (!container || !storage) return;
  const nvmes = storage.nvmes || [];
  if (container.children.length !== nvmes.length) {
    container.innerHTML = nvmes
      .map(
        (d) => `
      <article class="card">
        <div class="card-head">
          <div>
            <div class="card-kicker">NVME SSD • ${d.device.toUpperCase()}</div>
            <div class="card-title" style="max-width:none">${d.model}</div>
          </div>
          <span class="temp-chip" id="nvme-temp-${d.device}">${Math.round(d.temp_c)} °C</span>
        </div>
        <div class="nvme-stats">
          <div class="stat-box"><span>${t("nvme_cap")}</span><strong>${d.size_gb} GB</strong></div>
          <div class="stat-box"><span>${t("nvme_read")}</span><strong id="nvme-r-${d.device}">${d.read_mbs} MB/s</strong></div>
          <div class="stat-box"><span>${t("nvme_write")}</span><strong id="nvme-w-${d.device}">${d.write_mbs} MB/s</strong></div>
        </div>
        <div class="nvme-usage-wrap">
          <div class="nvme-usage-head">
            <span>${t("nvme_usage")}</span>
            <strong id="nvme-u-text-${d.device}">--</strong>
          </div>
          <div class="nvme-usage-bar"><span id="nvme-u-bar-${d.device}"></span></div>
        </div>
      </article>`
      )
      .join("");
  }
  nvmes.forEach((d) => {
    setTempChip(`nvme-temp-${d.device}`, d.temp_c);
    const rEl = document.getElementById(`nvme-r-${d.device}`);
    const wEl = document.getElementById(`nvme-w-${d.device}`);
    if (rEl) rEl.textContent = `${d.read_mbs} MB/s`;
    if (wEl) wEl.textContent = `${d.write_mbs} MB/s`;

    const uText = document.getElementById(`nvme-u-text-${d.device}`);
    const uBar = document.getElementById(`nvme-u-bar-${d.device}`);
    if (uText && uBar) {
      if (d.mounted && d.used_pct !== null && d.used_pct !== undefined) {
        const pct = Math.max(0, Math.min(100, d.used_pct));
        uText.textContent = `${Math.round(pct)}% (${d.used_gb} / ${d.mounted_total_gb} GB)`;
        uBar.style.width = `${pct}%`;
        uBar.classList.toggle("warn", pct >= 80 && pct < 92);
        uBar.classList.toggle("hot", pct >= 92);
      } else {
        uText.textContent = t("nvme_unmounted");
        uBar.style.width = "0%";
        uBar.classList.remove("warn", "hot");
      }
    }
  });
}

async function refreshTelemetry() {
  try {
    const data = await apiGet("/api/telemetry");
    const { cpu, gpu, ram, storage, power, history } = data;

    document.getElementById("cpu-model").textContent = cpu.model.replace(/Intel\(R\) Core\(TM\)\s*/i, "");
    document.getElementById("cpu-util-val").textContent = `${Math.round(cpu.util_pct)}%`;
    document.getElementById("cpu-ghz-val").textContent = `${cpu.max_ghz.toFixed(2)} GHz`;
    document.getElementById("cpu-core-max").textContent = `${Math.round(cpu.core_max_c)} °C`;
    document.getElementById("cpu-avg-ghz").textContent = `${cpu.avg_ghz.toFixed(2)} GHz`;
    setTempChip("cpu-temp-chip", cpu.temp_c);
    setGauge("gauge-cpu", cpu.util_pct);

    document.getElementById("gpu-model").textContent = gpu.name;
    document.getElementById("gpu-util-val").textContent = `${Math.round(gpu.util_pct)}%`;
    document.getElementById("gpu-watt-val").textContent = `${gpu.power_w.toFixed(1)} W`;
    document.getElementById("gpu-vram-val").textContent = `${gpu.vram_used_mb} / ${gpu.vram_total_mb} MB`;
    document.getElementById("gpu-clock-val").textContent = `${gpu.clock_mhz} MHz`;
    setTempChip("gpu-temp-chip", gpu.temp_c);
    setGauge("gauge-gpu", gpu.util_pct);

    document.getElementById("ram-total-chip").textContent = `${ram.total_gb} GB`;
    document.getElementById("ram-util-val").textContent = `${Math.round(ram.util_pct)}%`;
    document.getElementById("ram-used-val").textContent = `${ram.used_gb} GB`;
    document.getElementById("ram-avail-val").textContent = `${ram.avail_gb} GB`;
    document.getElementById("ram-swap-val").textContent = `${ram.swap_used_gb} / ${ram.swap_total_gb} GB`;
    setGauge("gauge-ram", ram.util_pct);

    const maxNvmeTemp = Math.max(0, ...(storage.nvmes || []).map((d) => d.temp_c || 0));
    const totalIo = (storage.nvmes || []).reduce((acc, d) => acc + d.read_mbs + d.write_mbs, 0);
    document.getElementById("ssd-util-val").textContent = `${Math.round(storage.root_pct)}%`;
    document.getElementById("ssd-used-val").textContent = `${storage.root_used_gb} / ${storage.root_total_gb} GB`;
    document.getElementById("ssd-count-val").textContent = `${(storage.nvmes || []).length}x NVMe`;
    document.getElementById("ssd-io-val").textContent = `${totalIo.toFixed(1)} MB/s`;
    setTempChip("ssd-temp-chip", maxNvmeTemp);
    setGauge("gauge-ssd", storage.root_pct);

    const acLabel = power.ac_online ? t("ac_power") : t("battery_power");
    document.getElementById("top-battery-text").textContent = `${acLabel} • ${power.battery_pct}%`;
    document.getElementById("cores-count-chip").textContent = `${cpu.core_count} ${t("threads_unit")}`;

    const hChip = document.getElementById("battery-health-chip");
    const hVal = document.getElementById("battery-health-val");
    const hBar = document.getElementById("battery-health-bar-fill");
    const hCap = document.getElementById("battery-health-cap");
    const hVolt = document.getElementById("battery-health-volt");
    if (hChip && hVal && hBar) {
      if (power.health_pct !== null && power.health_pct !== undefined) {
        const hp = Math.max(0, Math.min(100, power.health_pct));
        const grade = hp >= 80 ? t("batt_good") : hp >= 55 ? t("batt_fair") : t("batt_low");
        hChip.textContent = `${hp.toFixed(1)}% • ${grade}`;
        hChip.classList.remove("neutral", "warm", "hot");
        if (hp < 55) hChip.classList.add("hot");
        else if (hp < 80) hChip.classList.add("warm");
        hVal.textContent = `${hp.toFixed(1)}%`;
        hBar.style.width = `${hp}%`;
        hBar.classList.toggle("warn", hp >= 55 && hp < 80);
        hBar.classList.toggle("hot", hp < 55);
      } else {
        hChip.textContent = "--";
        hVal.textContent = "--";
        hBar.style.width = "0%";
      }
      if (hCap) {
        hCap.textContent =
          power.full_wh != null && power.design_wh != null
            ? `${power.full_wh} / ${power.design_wh} Wh`
            : "--";
      }
      if (hVolt) {
        const parts = [];
        if (power.voltage_v != null) parts.push(`${power.voltage_v} V`);
        if (power.cycle_count != null) parts.push(`${power.cycle_count} ${t("batt_cycles")}`);
        hVolt.textContent = parts.join(" • ") || "--";
      }
    }

    renderCores(cpu.cores_pct);
    renderNvmes(storage);
    drawTelemetryChart(history);
  } catch (err) {
    console.error("Telemetry error:", err);
  }
}

/* ---------------- HARDWARE / PERFORMANCE ---------------- */
function getChargeLabels() {
  return {
    high_capacity: [t("charge_high_title"), t("charge_high_sub")],
    balanced: [t("charge_bal_title"), t("charge_bal_sub")],
    stationary: [t("charge_stat_title"), t("charge_stat_sub")],
  };
}

function setBadge(id, ok, textOk, textFail) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = ok ? textOk : textFail;
  el.classList.toggle("ok", !!ok);
  el.classList.toggle("warn", !ok);
}

async function refreshHardware() {
  try {
    const hw = await apiGet("/api/hardware");
    setThemeFromProfile(hw.active_profile_id);

    setBadge("badge-tccd", hw.tccd_online, t("status_active"), t("status_off"));
    setBadge("badge-kb", hw.rgb_devices?.keyboard?.accessible, t("status_connected"), t("status_none"));
    setBadge("badge-bar", hw.rgb_devices?.lightbar?.accessible, t("status_connected"), t("status_none"));
    setBadge("badge-led", hw.led_helper_installed, t("status_ready"), t("status_not_installed"));
    setBadge("badge-daemon", true, t("status_active"), t("status_off"));

    document.querySelectorAll(".qmode-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.profile === hw.active_profile_id);
    });

    const modesGrid = document.getElementById("perf-modes-grid");
    modesGrid.innerHTML = (hw.profiles || [])
      .map(
        (p) => `
      <button class="perf-card ${p.id === hw.active_profile_id ? "active" : ""}" data-profile="${p.id}">
        <div class="perf-card-top">
          <span class="perf-name">${p.name}</span>
          <span class="led-pip level-${p.led_level}"></span>
        </div>
        <div class="perf-desc">${p.description || t("perf_custom_desc")}</div>
        <div class="perf-meta">
          <span>Fan: ${p.fan_min}–${p.fan_max}%</span>
          <span>Max: ${(p.max_mhz / 1000).toFixed(1)} GHz</span>
        </div>
      </button>`
      )
      .join("");

    modesGrid.querySelectorAll(".perf-card").forEach((card) => {
      card.addEventListener("click", async () => {
        await apiPost("/api/hardware/profile", { profile_id: card.dataset.profile });
        await refreshHardware();
        await refreshRgbState(true);
      });
    });

    const chargeLabels = getChargeLabels();
    const chargeGrid = document.getElementById("charging-grid");
    chargeGrid.innerHTML = (hw.charging_profiles || [])
      .map((cp) => {
        const [title, sub] = chargeLabels[cp] || [cp, ""];
        return `
        <button class="charge-btn ${cp === hw.current_charging_profile ? "active" : ""}" data-cp="${cp}">
          <div>
            <div style="font-weight:700">${title}</div>
            <div style="font-size:11px;color:var(--muted)">${sub}</div>
          </div>
          <span>${cp === hw.current_charging_profile ? "●" : "○"}</span>
        </button>`;
      })
      .join("");

    chargeGrid.querySelectorAll(".charge-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiPost("/api/hardware/charging", { charging_profile: btn.dataset.cp });
        await refreshHardware();
      });
    });

    document.getElementById("toggle-touchpad").checked = !!hw.touchpad_enabled;
    const fnToggle = document.getElementById("toggle-fnlock");
    fnToggle.disabled = !hw.fn_lock_supported;
    fnToggle.checked = !!hw.fn_lock_enabled;
  } catch (err) {
    console.error("Hardware refresh error:", err);
  }
}

document.querySelectorAll(".qmode-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    await apiPost("/api/hardware/profile", { profile_id: btn.dataset.profile });
    await refreshHardware();
    await refreshRgbState(true);
  });
});

document.getElementById("toggle-touchpad").addEventListener("change", async (e) => {
  await apiPost("/api/hardware/touchpad", { enabled: e.target.checked });
});

document.getElementById("toggle-fnlock").addEventListener("change", async (e) => {
  await apiPost("/api/hardware/fn-lock", { enabled: e.target.checked });
});

document.getElementById("toggle-perf-rgb-sync").addEventListener("change", async (e) => {
  const next = await postRgbConfig({ sync_with_perf_mode: e.target.checked });
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

/* ---------------- RGB STUDIO ---------------- */
const BAR_ZONE_MAP = [0, 0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 5, 5, 6, 6, 6];
let barPaintTimer = null;
let activeSingleLedIdx = null;

function hexToRgbTuple(hex) {
  const s = (hex || "#00e676").replace("#", "");
  if (s.length !== 6) return [0, 230, 118];
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}

function rgbTupleToHex([r, g, b]) {
  const toH = (v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0");
  return `#${toH(r)}${toH(g)}${toH(b)}`;
}

function lerpHex(hex1, hex2, t) {
  const a = hexToRgbTuple(hex1);
  const b = hexToRgbTuple(hex2);
  return rgbTupleToHex([
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
  ]);
}

function ensurePerLedBuffer() {
  if (pendingBarLeds) return pendingBarLeds;
  if (!rgbState?.config) {
    pendingBarLeds = Array(22).fill("#00e676");
    return pendingBarLeds;
  }
  if (rgbState.config.bar_mode !== "per_led") {
    const zones = rgbState.config.bar_zones || Array(7).fill("#00e676");
    rgbState.config.bar_leds = BAR_ZONE_MAP.map((z) => zones[z] || "#00e676");
    rgbState.config.bar_mode = "per_led";
    lastPaintHadModeSwitch = true;
    syncRgbFormControls(rgbState);
  } else {
    rgbState.config.bar_leds = [...(rgbState.config.bar_leds || Array(22).fill("#00e676"))];
  }
  pendingBarLeds = [...rgbState.config.bar_leds];
  return pendingBarLeds;
}

function buildPerLedPatch(leds) {
  const patch = {
    bar_mode: "per_led",
    bar_leds: [...leds],
  };
  const cfg = rgbState?.config;
  if (cfg) {
    if (["wave", "spectrum", "off"].includes(cfg.effect)) {
      patch.effect = "static";
      cfg.effect = "static";
      lastPaintHadModeSwitch = true;
    }
    if (!cfg.bar_enabled) {
      patch.bar_enabled = true;
      cfg.bar_enabled = true;
      lastPaintHadModeSwitch = true;
    }
    if ((cfg.bar_brightness ?? cfg.brightness ?? 0) === 0) {
      patch.bar_brightness = 85;
      cfg.bar_brightness = 85;
      lastPaintHadModeSwitch = true;
    }
  }
  return patch;
}

async function flushPendingBarPaint() {
  if (barPaintTimer !== null) {
    clearTimeout(barPaintTimer);
    barPaintTimer = null;
  }
  if (!pendingBarLeds) return;
  const ledsSnapshot = [...pendingBarLeds];
  const patch = buildPerLedPatch(ledsSnapshot);
  const needUiSync = lastPaintHadModeSwitch;
  lastPaintHadModeSwitch = false;
  pendingBarLeds = null;
  try {
    const next = await postRgbConfig(patch);
    rgbState = next;
    if (needUiSync) {
      syncRgbFormControls(next);
    }
    renderRgbPreview(next);
  } catch (err) {
    console.error("Per-LED paint error:", err);
  }
}

function setSingleBarLedColor(idx, colorHex, forcePost = false) {
  const leds = ensurePerLedBuffer();
  if (!forcePost && leds[idx] === colorHex) return;
  leds[idx] = colorHex;
  if (rgbState?.config) {
    rgbState.config.bar_leds = [...leds];
  }

  const ledEl = document.querySelector(`#lightbar-preview-leds .bar-led[data-led="${idx}"]`);
  if (ledEl) {
    ledEl.style.backgroundColor = colorHex;
    ledEl.style.boxShadow = `0 0 10px ${colorHex}`;
  }

  if (barPaintTimer !== null) {
    clearTimeout(barPaintTimer);
  }
  barPaintTimer = setTimeout(() => {
    barPaintTimer = null;
    if (!isPointerPainting) {
      flushPendingBarPaint();
    }
  }, forcePost ? 10 : 60);
}

function paintBarLed(idx) {
  const brush = document.getElementById("bar-brush-color").value;
  setSingleBarLedColor(idx, brush, false);
}

function openSingleLedPicker(idx) {
  activeSingleLedIdx = idx;
  const picker = document.getElementById("single-led-picker");
  if (!picker) return;
  const leds = pendingBarLeds
    ? pendingBarLeds
    : rgbState?.config?.bar_mode === "per_led"
      ? (rgbState.config.bar_leds || [])
      : BAR_ZONE_MAP.map((z) => rgbState?.config?.bar_zones?.[z] || "#00e676");
  picker.value = leds[idx] || "#00e676";
  picker.click();
}

document.getElementById("single-led-picker")?.addEventListener("input", (e) => {
  if (activeSingleLedIdx !== null) {
    setSingleBarLedColor(activeSingleLedIdx, e.target.value, true);
  }
});

window.addEventListener("pointerup", () => {
  if (isPointerPainting) {
    isPointerPainting = false;
    flushPendingBarPaint();
  }
});

window.addEventListener("pointercancel", () => {
  if (isPointerPainting) {
    isPointerPainting = false;
    flushPendingBarPaint();
  }
});

function initLightbarDom() {
  const strip = document.getElementById("lightbar-preview-leds");
  if (strip && strip.children.length === 0) {
    strip.innerHTML = Array.from(
      { length: 22 },
      (_, i) => `<div class="bar-led" data-led="${i}" title="LED ${i + 1} — Sol tık/sürükle: boya • Sağ tık: renk seç"></div>`
    ).join("");
    strip.querySelectorAll(".bar-led").forEach((el) => {
      const idx = Number(el.dataset.led);
      el.addEventListener("pointerdown", (e) => {
        if (e.button === 2) return;
        e.preventDefault();
        isPointerPainting = true;
        paintBarLed(idx);
      });
      el.addEventListener("pointerenter", (e) => {
        if (isPointerPainting || e.buttons === 1) {
          isPointerPainting = true;
          paintBarLed(idx);
        }
      });
      el.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        isPointerPainting = false;
        openSingleLedPicker(idx);
      });
      el.addEventListener("dblclick", (e) => {
        e.preventDefault();
        isPointerPainting = false;
        openSingleLedPicker(idx);
      });
    });
  }
}

function renderRgbPreview(state) {
  const preview = state.preview || {};
  const kbZones = preview.kb || [];
  document.querySelectorAll("#kb-preview-zones .kb-zone").forEach((el, idx) => {
    const col = kbZones[idx] || "#000000";
    el.style.background = col === "#000000" ? "#141920" : `linear-gradient(180deg, ${col}55, ${col}aa)`;
    el.style.boxShadow = col === "#000000" ? "none" : `0 0 18px ${col}66, inset 0 0 12px ${col}44`;
    el.style.borderColor = col === "#000000" ? "rgba(255,255,255,0.12)" : col;
  });

  const barLeds = preview.bar || [];
  const barEls = document.querySelectorAll("#lightbar-preview-leds .bar-led");
  barEls.forEach((el, idx) => {
    const col = barLeds[idx] || "#000000";
    el.style.backgroundColor = col === "#000000" ? "#1d2530" : col;
    el.style.boxShadow = col === "#000000" ? "none" : `0 0 10px ${col}`;
  });

  const meter = document.getElementById("audio-meter");
  const isAudio = ["audio_vu", "audio_pulse"].includes(state.config?.effect);
  meter.classList.toggle("visible", isAudio);
  if (isAudio) {
    const bands = preview.audio_bands || [];
    meter.querySelectorAll(".audio-bar").forEach((bar, idx) => {
      const val = bands[idx] || 0;
      bar.style.height = `${Math.max(4, Math.round(val * 28))}px`;
    });
  }
}

function syncModeSyncDropdowns(state) {
  const cfg = state.config || {};
  const presets = state.presets || [];
  const mapping = cfg.perf_mode_presets || {};
  const mapEl = document.getElementById("mode-sync-map");
  if (mapEl) mapEl.classList.toggle("disabled", !cfg.sync_with_perf_mode);

  document.querySelectorAll(".sync-select").forEach((dd) => {
    const perfId = dd.dataset.perf;
    const selectedPresetId = mapping[perfId] || "";
    const labelEl = dd.querySelector(".sync-label");
    const menu = dd.querySelector(".custom-select-menu");
    const trigger = dd.querySelector(".custom-select-trigger");

    const activePreset = presets.find((p) => p.id === selectedPresetId);
    if (labelEl) labelEl.textContent = activePreset ? i18n.presetName(activePreset) : t("select_placeholder");

    if (menu) {
      menu.innerHTML = presets
        .map(
          (p) =>
            `<button type="button" class="custom-option ${p.id === selectedPresetId ? "active" : ""}" data-preset="${p.id}">${i18n.presetName(p)}</button>`
        )
        .join("");

      menu.querySelectorAll(".custom-option").forEach((opt) => {
        opt.addEventListener("click", async () => {
          dd.classList.remove("open");
          if (trigger) trigger.setAttribute("aria-expanded", "false");
          const nextMap = { ...(rgbState?.config?.perf_mode_presets || {}), [perfId]: opt.dataset.preset };
          const next = await postRgbConfig({ perf_mode_presets: nextMap });
          rgbState = next;
          syncRgbFormControls(next);
          renderRgbPreview(next);
        });
      });
    }
  });
}

function syncRgbFormControls(state) {
  const cfg = state.config || {};
  document.getElementById("rgb-kb-enabled").checked = !!cfg.kb_enabled;
  document.getElementById("rgb-bar-enabled").checked = !!cfg.bar_enabled;
  document.getElementById("toggle-perf-rgb-sync").checked = !!cfg.sync_with_perf_mode;
  syncModeSyncDropdowns(state);

  document.getElementById("rgb-brightness").value = cfg.brightness ?? 85;
  document.getElementById("rgb-bright-val").textContent = `${cfg.brightness ?? 85}%`;
  const barBright = cfg.bar_brightness ?? cfg.brightness ?? 85;
  document.getElementById("rgb-bar-brightness").value = barBright;
  document.getElementById("rgb-bar-bright-val").textContent = `${barBright}%`;
  document.getElementById("rgb-speed").value = cfg.speed ?? 45;
  document.getElementById("rgb-speed-val").textContent = `${cfg.speed ?? 45}%`;

  document.querySelectorAll(".effect-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.effect === cfg.effect);
  });

  document.querySelectorAll(".kb-color-input").forEach((inp) => {
    const idx = Number(inp.dataset.zone);
    inp.value = (cfg.kb_zones && cfg.kb_zones[idx]) || "#00e676";
  });

  const barMode = cfg.bar_mode === "per_led" ? "per_led" : "zones";
  document.querySelectorAll(".bar-mode-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.barmode === barMode);
  });
  document.getElementById("bar-zones-panel").style.display = barMode === "zones" ? "" : "none";
  document.getElementById("bar-perled-panel").style.display = barMode === "per_led" ? "" : "none";
  document.querySelectorAll("#lightbar-preview-leds .bar-led").forEach((el) => {
    el.classList.toggle("paintable", barMode === "per_led");
  });

  document.querySelectorAll(".bar-zone-input").forEach((inp) => {
    const idx = Number(inp.dataset.bzone);
    inp.value = (cfg.bar_zones && cfg.bar_zones[idx]) || "#00e676";
  });

  syncAudioDropdown(cfg.audio_source || "@DEFAULT_MONITOR@");

  const pGrid = document.getElementById("rgb-presets-grid");
  pGrid.innerHTML = (state.presets || [])
    .map(
      (p) => `
    <div class="preset-btn ${p.id === cfg.active_preset_id ? "active" : ""}" data-preset="${p.id}">
      <div style="display:flex;align-items:center;gap:8px;overflow:hidden">
        <span class="preset-swatch" style="background:${p.bar_color1 || "#00e676"}"></span>
        <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${i18n.presetName(p)}</span>
      </div>
      ${p.builtin ? "" : `<button class="preset-del" data-del="${p.id}" title="${t("btn_delete")}">✕</button>`}
    </div>`
    )
    .join("");

  pGrid.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const delId = e.target?.dataset?.del;
      if (delId) {
        e.stopPropagation();
        const next = await apiPost("/api/rgb/preset/delete", { preset_id: delId });
        rgbState = next;
        syncRgbFormControls(next);
        return;
      }
      const next = await apiPost("/api/rgb/preset/apply", { preset_id: btn.dataset.preset });
      rgbState = next;
      syncRgbFormControls(next);
      renderRgbPreview(next);
    });
  });
}

async function refreshRgbState(syncForm = false) {
  if (!syncForm && (isPointerPainting || barPaintTimer !== null || inFlightRgbWrites > 0)) {
    return;
  }
  try {
    const st = await apiGet("/api/rgb/state");
    if (!syncForm && (isPointerPainting || barPaintTimer !== null || inFlightRgbWrites > 0)) {
      return;
    }
    rgbState = st;
    renderRgbPreview(st);
    if (syncForm) syncRgbFormControls(st);
  } catch (err) {
    console.error("RGB state error:", err);
  }
}

let audioSourcesList = [];

function syncAudioDropdown(selectedName) {
  const menu = document.getElementById("audio-source-menu");
  const labelEl = document.getElementById("audio-source-label");
  if (!menu || !labelEl) return;
  const found = audioSourcesList.find((s) => s.name === selectedName);
  if (found) {
    labelEl.textContent = found.name === "@DEFAULT_MONITOR@" ? t("audio_default") : found.label;
  }
  menu.querySelectorAll(".custom-option").forEach((opt) => {
    if (opt.dataset.value === "@DEFAULT_MONITOR@") {
      opt.textContent = t("audio_default");
    }
    opt.classList.toggle("active", opt.dataset.value === selectedName);
  });
}

async function loadAudioSources() {
  try {
    const data = await apiGet("/api/audio/sources");
    audioSourcesList = data.sources || [];
    const menu = document.getElementById("audio-source-menu");
    const dd = document.getElementById("audio-source-dropdown");
    const trigger = document.getElementById("audio-source-trigger");
    if (!menu || !dd || !trigger) return;

    menu.innerHTML = audioSourcesList
      .map((s) => `<button type="button" class="custom-option" data-value="${s.name}">${s.label}</button>`)
      .join("");

    menu.querySelectorAll(".custom-option").forEach((opt) => {
      opt.addEventListener("click", async () => {
        const val = opt.dataset.value;
        dd.classList.remove("open");
        trigger.setAttribute("aria-expanded", "false");
        syncAudioDropdown(val);
        const next = await postRgbConfig({ audio_source: val });
        rgbState = next;
      });
    });

    syncAudioDropdown(rgbState?.config?.audio_source || "@DEFAULT_MONITOR@");
  } catch (err) {
    console.error("Audio sources error:", err);
  }
}

(() => {
  document.querySelectorAll(".custom-select").forEach((dd) => {
    const trigger = dd.querySelector(".custom-select-trigger");
    if (!trigger) return;
    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !dd.classList.contains("open");
      document.querySelectorAll(".custom-select.open").forEach((other) => {
        other.classList.remove("open");
        const t = other.querySelector(".custom-select-trigger");
        if (t) t.setAttribute("aria-expanded", "false");
      });
      dd.classList.toggle("open", willOpen);
      trigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".custom-select")) {
      document.querySelectorAll(".custom-select.open").forEach((dd) => {
        dd.classList.remove("open");
        const t = dd.querySelector(".custom-select-trigger");
        if (t) t.setAttribute("aria-expanded", "false");
      });
    }
  });
})();

document.querySelectorAll(".effect-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const effect = btn.dataset.effect;
    const patch = { effect };
    if (effect !== "off" && rgbState?.config && !rgbState.config.kb_enabled && !rgbState.config.bar_enabled) {
      patch.kb_enabled = true;
      patch.bar_enabled = true;
      if ((rgbState.config.brightness || 0) === 0) patch.brightness = 85;
      if ((rgbState.config.bar_brightness ?? rgbState.config.brightness ?? 0) === 0) patch.bar_brightness = 85;
    }
    const next = await postRgbConfig(patch);
    rgbState = next;
    syncRgbFormControls(next);
    renderRgbPreview(next);
  });
});

document.getElementById("rgb-kb-enabled").addEventListener("change", async (e) => {
  const next = await postRgbConfig({ kb_enabled: e.target.checked });
  rgbState = next;
  syncRgbFormControls(next);
});

document.getElementById("rgb-bar-enabled").addEventListener("change", async (e) => {
  const next = await postRgbConfig({ bar_enabled: e.target.checked });
  rgbState = next;
  syncRgbFormControls(next);
});

document.getElementById("rgb-brightness").addEventListener("input", async (e) => {
  const val = Number(e.target.value);
  document.getElementById("rgb-bright-val").textContent = `${val}%`;
  const next = await postRgbConfig({ brightness: val });
  rgbState = next;
});

document.getElementById("rgb-bar-brightness").addEventListener("input", async (e) => {
  const val = Number(e.target.value);
  document.getElementById("rgb-bar-bright-val").textContent = `${val}%`;
  const next = await postRgbConfig({ bar_brightness: val });
  rgbState = next;
});

document.getElementById("rgb-speed").addEventListener("input", async (e) => {
  const val = Number(e.target.value);
  document.getElementById("rgb-speed-val").textContent = `${val}%`;
  const next = await postRgbConfig({ speed: val });
  rgbState = next;
});

document.querySelectorAll(".kb-color-input").forEach((inp) => {
  inp.addEventListener("input", async () => {
    const zones = Array.from(document.querySelectorAll(".kb-color-input")).map((el) => el.value);
    const next = await postRgbConfig({ kb_zones: zones });
    rgbState = next;
    renderRgbPreview(next);
  });
});

document.querySelectorAll("#kb-preview-zones .kb-zone").forEach((zoneEl) => {
  zoneEl.addEventListener("click", () => {
    const idx = zoneEl.dataset.zone;
    const inp = document.querySelector(`.kb-color-input[data-zone="${idx}"]`);
    if (inp) inp.click();
  });
});

document.getElementById("apply-all-zones-btn").addEventListener("click", async () => {
  const c0 = document.querySelector('.kb-color-input[data-zone="0"]').value;
  const next = await postRgbConfig({ kb_zones: [c0, c0, c0, c0] });
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.querySelectorAll(".bar-mode-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    pendingBarLeds = null;
    const patch = { bar_mode: btn.dataset.barmode };
    if (btn.dataset.barmode === "per_led" && rgbState?.config && ["wave", "spectrum", "off"].includes(rgbState.config.effect)) {
      patch.effect = "static";
    }
    const next = await postRgbConfig(patch);
    rgbState = next;
    syncRgbFormControls(next);
    renderRgbPreview(next);
  });
});

document.querySelectorAll(".bar-zone-input").forEach((inp) => {
  inp.addEventListener("input", async () => {
    const zones = Array.from(document.querySelectorAll(".bar-zone-input")).map((el) => el.value);
    const next = await postRgbConfig({ bar_mode: "zones", bar_zones: zones });
    rgbState = next;
    renderRgbPreview(next);
  });
});

document.querySelectorAll(".bar-zone-pickers label[data-bzone]").forEach((lbl) => {
  const zoneIdx = Number(lbl.dataset.bzone);
  lbl.addEventListener("mouseenter", () => {
    document.querySelectorAll("#lightbar-preview-leds .bar-led").forEach((el, i) => {
      el.classList.toggle("zone-highlight", BAR_ZONE_MAP[i] === zoneIdx);
    });
  });
  lbl.addEventListener("mouseleave", () => {
    document.querySelectorAll("#lightbar-preview-leds .bar-led.zone-highlight").forEach((el) => {
      el.classList.remove("zone-highlight");
    });
  });
});

document.getElementById("bar-gradient-btn").addEventListener("click", async () => {
  const inputs = Array.from(document.querySelectorAll(".bar-zone-input"));
  const c1 = inputs[0].value;
  const c2 = inputs[6].value;
  const zones = Array.from({ length: 7 }, (_, i) => lerpHex(c1, c2, i / 6));
  const next = await postRgbConfig({ bar_mode: "zones", bar_zones: zones });
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.getElementById("bar-solid-btn").addEventListener("click", async () => {
  const c0 = document.querySelector('.bar-zone-input[data-bzone="0"]').value;
  const zones = Array(7).fill(c0);
  const next = await postRgbConfig({ bar_mode: "zones", bar_zones: zones });
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.getElementById("bar-copy-kb-btn").addEventListener("click", async () => {
  const kb = Array.from(document.querySelectorAll(".kb-color-input")).map((el) => el.value);
  const zones = [kb[0], lerpHex(kb[0], kb[1], 0.5), kb[1], lerpHex(kb[1], kb[2], 0.5), kb[2], lerpHex(kb[2], kb[3], 0.5), kb[3]];
  const next = await postRgbConfig({ bar_mode: "zones", bar_zones: zones });
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.getElementById("bar-paint-all-btn").addEventListener("click", async () => {
  pendingBarLeds = null;
  const brush = document.getElementById("bar-brush-color").value;
  const leds = Array(22).fill(brush);
  const patch = buildPerLedPatch(leds);
  const next = await postRgbConfig(patch);
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.getElementById("bar-reset-from-zones-btn").addEventListener("click", async () => {
  pendingBarLeds = null;
  const zones = Array.from(document.querySelectorAll(".bar-zone-input")).map((el) => el.value);
  const leds = BAR_ZONE_MAP.map((z) => zones[z]);
  const patch = buildPerLedPatch(leds);
  const next = await postRgbConfig(patch);
  rgbState = next;
  syncRgbFormControls(next);
  renderRgbPreview(next);
});

document.getElementById("save-preset-btn").addEventListener("click", async () => {
  const inp = document.getElementById("custom-preset-name");
  const name = inp.value.trim();
  if (!name) return;
  const next = await apiPost("/api/rgb/preset/save", { name });
  inp.value = "";
  rgbState = next;
  syncRgbFormControls(next);
});

let lastSyncedProfileId = "";

async function pollActiveProfileFast() {
  try {
    const act = await apiGet("/api/hardware/active");
    const pid = act.active_profile_id || "";
    if (!pid) return;
    if (pid !== lastSyncedProfileId || act.changed) {
      lastSyncedProfileId = pid;
      setThemeFromProfile(pid);
      document.querySelectorAll(".qmode-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.profile === pid);
      });
      document.querySelectorAll(".perf-card").forEach((card) => {
        card.classList.toggle("active", card.dataset.profile === pid);
      });
      if (act.changed) {
        await refreshRgbState(true);
      }
    }
  } catch (err) {
    console.error("Fast profile poll error:", err);
  }
}

/* ---------------- LANGUAGE SWITCHER ---------------- */
document.querySelectorAll("#lang-menu .custom-option").forEach((opt) => {
  opt.addEventListener("click", async () => {
    const code = opt.dataset.lang;
    const dd = document.getElementById("lang-dropdown");
    const trigger = document.getElementById("lang-trigger");
    if (dd) dd.classList.remove("open");
    if (trigger) trigger.setAttribute("aria-expanded", "false");
    i18n.setLang(code);
    const nvmeBox = document.getElementById("nvme-cards-container");
    if (nvmeBox) nvmeBox.innerHTML = "";
    document.querySelectorAll("#lightbar-preview-leds .bar-led").forEach((el, i) => {
      el.title = `LED ${i + 1} — ${t("led_tooltip")}`;
    });
    if (rgbState) syncRgbFormControls(rgbState);
    await refreshHardware();
    await refreshTelemetry();
  });
});

/* ---------------- BOOT ---------------- */
(async function boot() {
  i18n.applyStaticDom();
  initLightbarDom();
  await loadAudioSources();
  await refreshHardware();
  await refreshRgbState(true);
  await refreshTelemetry();

  setInterval(refreshTelemetry, 1000);
  setInterval(pollActiveProfileFast, 400);
  setInterval(refreshHardware, 4000);
  setInterval(() => {
    if (activeTab === "rgb") refreshRgbState(false);
  }, 90);
})();
