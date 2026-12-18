let learningChartInstance = null;
let timelineChartInstance = null;
let comparisonChartInstance = null;
let realisticComparisonChartInstance = null;
let realisticTrajectoryChartInstance = null;
let pollTimer = null;
let latestResults = null;
let activeTimelineMetric = "queue";

Chart.defaults.font.family = "'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
Chart.defaults.font.size = 11;
Chart.defaults.color = "#64748b";

const COLORS = {
  rl: "#1f4e79",
  rlFill: "rgba(31, 78, 121, 0.08)",
  rlAlt: "#0f766e",
  fixed: "#64748b",
  fixedBar: "#cbd5e1",
  fixedLight: "#94a3b8",
  amber: "#b45309",
  grid: "#e2e8f0"
};

function showBanner(msg, type = "") {
  const el = document.getElementById("statusBanner");
  el.textContent = msg;
  el.className = "banner-box " + type;
  el.style.display = "block";
}

function hideBanner() {
  const el = document.getElementById("statusBanner");
  el.style.display = "none";
}

function formatDelta(fixedVal, rlVal) {
  const f = Number(fixedVal);
  const r = Number(rlVal);
  if (!Number.isFinite(f) || !Number.isFinite(r) || f === 0) {
    return { text: "0.0%", cls: "neutral" };
  }
  const diff = ((f - r) / f) * 100;
  if (Math.abs(diff) < 0.05) {
    return { text: "0.0%", cls: "neutral" };
  }
  if (diff > 0) {
    return { text: `-${diff.toFixed(1)}%`, cls: "positive" };
  }
  return { text: `+${Math.abs(diff).toFixed(1)}%`, cls: "negative" };
}

function formatThroughputDelta(fixedVal, rlVal) {
  const f = Number(fixedVal);
  const r = Number(rlVal);
  if (!Number.isFinite(f) || f === 0 || !Number.isFinite(r)) {
    return { text: "—", cls: "neutral" };
  }
  if (r === f) {
    return { text: "Matched", cls: "neutral" };
  }
  const diff = ((r - f) / f) * 100;
  return diff > 0
    ? { text: `+${diff.toFixed(1)}%`, cls: "positive" }
    : { text: `${diff.toFixed(1)}%`, cls: "negative" };
}

function renderBlankSlate() {
  const blanks = [
    { label: "Average queue length", sub: "Fixed: —" },
    { label: "Average waiting time", sub: "Fixed: —" },
    { label: "Maximum waiting time", sub: "Fixed: —" },
    { label: "Completed vehicles", sub: "Fixed: —" }
  ];

  document.getElementById("kpiGrid").innerHTML = blanks.map(k => `
    <div class="kpi-cell">
      <div class="kpi-title">${k.label}</div>
      <div class="kpi-figure mono empty">—</div>
      <div class="kpi-compare mono">
        <span>${k.sub}</span>
        <span class="delta-tag neutral">Untrained</span>
      </div>
    </div>
  `).join("");

  document.getElementById("benchmarkTableBody").innerHTML = blanks.map(k => `
    <tr>
      <td class="metric-name">${k.label}</td>
      <td class="num">—</td>
      <td class="num">—</td>
      <td class="num delta-neutral">—</td>
    </tr>
  `).join("");

  renderComparisonChart(null, null);
  renderTimelineChart(null, null);
}

function renderComparisonChart(f, q) {
  const fixedData = f ? [f.avg_queue, f.avg_wait, f.max_wait] : [0, 0, 0];
  const rlData = q ? [q.avg_queue, q.avg_wait, q.max_wait] : [0, 0, 0];

  if (comparisonChartInstance) {
    comparisonChartInstance.data.datasets[0].data = fixedData;
    comparisonChartInstance.data.datasets[1].data = rlData;
    comparisonChartInstance.update("none");
    return;
  }

  comparisonChartInstance = new Chart(document.getElementById("comparisonChart"), {
    type: "bar",
    data: {
      labels: ["Avg queue (veh)", "Avg wait (s)", "Max wait (s)"],
      datasets: [
        {
          label: "Fixed-time (30s/30s)",
          data: fixedData,
          backgroundColor: COLORS.fixedBar,
          borderRadius: 3
        },
        {
          label: "Q-learning",
          data: rlData,
          backgroundColor: COLORS.rl,
          borderRadius: 3
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: COLORS.grid }, beginAtZero: true }
      }
    }
  });
}

function renderLearningChart(hist, fixedBaseline) {
  const labels = Array.from({ length: 15 }, (_, i) => `Ep ${i + 1}`);
  const waitSeries = labels.map((_, idx) => (hist[idx] ? hist[idx].avg_wait : null));
  const queueSeries = labels.map((_, idx) => (hist[idx] ? hist[idx].avg_queue : null));
  const fixedWaitSeries = labels.map(() => (fixedBaseline ? fixedBaseline.avg_wait : null));
  const fixedQueueSeries = labels.map(() => (fixedBaseline ? fixedBaseline.avg_queue : null));

  if (learningChartInstance) {
    learningChartInstance.data.datasets[0].data = waitSeries;
    learningChartInstance.data.datasets[1].data = fixedWaitSeries;
    learningChartInstance.data.datasets[2].data = queueSeries;
    learningChartInstance.data.datasets[3].data = fixedQueueSeries;
    learningChartInstance.update("none");
    return;
  }

  learningChartInstance = new Chart(document.getElementById("learningChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Q-learning avg wait (s)",
          data: waitSeries,
          borderColor: COLORS.rl,
          backgroundColor: COLORS.rlFill,
          borderWidth: 2,
          pointRadius: 2.5,
          tension: 0.18,
          fill: true
        },
        {
          label: "Fixed-time avg wait (s)",
          data: fixedWaitSeries,
          borderColor: COLORS.fixed,
          borderWidth: 1.5,
          borderDash: [5, 4],
          pointRadius: 0,
          tension: 0
        },
        {
          label: "Q-learning avg queue (veh)",
          data: queueSeries,
          borderColor: COLORS.rlAlt,
          borderWidth: 2,
          pointRadius: 2.5,
          tension: 0.18
        },
        {
          label: "Fixed-time avg queue (veh)",
          data: fixedQueueSeries,
          borderColor: COLORS.fixedLight,
          borderWidth: 1.5,
          borderDash: [3, 4],
          pointRadius: 0,
          tension: 0
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: COLORS.grid }, beginAtZero: true }
      }
    }
  });
}

function renderTimelineChart(fixedTimeline, rlTimeline) {
  const defaultLabels = Array.from({ length: 28 }, (_, i) => `${(i + 1) * 25}s`);
  const labels = fixedTimeline && fixedTimeline.length
    ? fixedTimeline.map(pt => `${pt.time}s`)
    : defaultLabels;

  const fixedSeries = fixedTimeline && fixedTimeline.length
    ? fixedTimeline.map(pt => pt[activeTimelineMetric])
    : labels.map(() => null);

  const rlSeries = rlTimeline && rlTimeline.length
    ? rlTimeline.map(pt => pt[activeTimelineMetric])
    : labels.map(() => null);

  const unitLabel = activeTimelineMetric === "queue" ? "Queued vehicles" : "Avg wait (s)";

  if (timelineChartInstance) {
    timelineChartInstance.data.labels = labels;
    timelineChartInstance.data.datasets[0].label = `Fixed-time (30s/30s) — ${unitLabel}`;
    timelineChartInstance.data.datasets[0].data = fixedSeries;
    timelineChartInstance.data.datasets[1].label = `Q-learning — ${unitLabel}`;
    timelineChartInstance.data.datasets[1].data = rlSeries;
    timelineChartInstance.update("none");
    return;
  }

  timelineChartInstance = new Chart(document.getElementById("timelineChart"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: `Fixed-time (30s/30s) — ${unitLabel}`,
          data: fixedSeries,
          borderColor: COLORS.fixed,
          borderWidth: 1.8,
          borderDash: [5, 4],
          pointRadius: 1.5,
          tension: 0.2
        },
        {
          label: `Q-learning — ${unitLabel}`,
          data: rlSeries,
          borderColor: COLORS.rl,
          backgroundColor: COLORS.rlFill,
          borderWidth: 2,
          pointRadius: 2,
          tension: 0.2,
          fill: true
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: COLORS.grid }, beginAtZero: true }
      }
    }
  });
}

function switchTimelineMetric(metric) {
  activeTimelineMetric = metric;
  document.getElementById("tabQueue").classList.toggle("active", metric === "queue");
  document.getElementById("tabWait").classList.toggle("active", metric === "avg_wait");
  if (latestResults) {
    renderTimelineChart(latestResults.fixed_time.timeline, latestResults.q_learning.timeline);
  }
}

function applyTrainedResults(rl) {
  latestResults = rl;
  const f = rl.fixed_time;
  const q = rl.q_learning;

  const qDelta = formatDelta(f.avg_queue, q.avg_queue);
  const wDelta = formatDelta(f.avg_wait, q.avg_wait);
  const mDelta = formatDelta(f.max_wait, q.max_wait);
  const tDelta = formatThroughputDelta(f.throughput, q.throughput);

  const kpis = [
    { label: "Average queue length", val: `${q.avg_queue} veh`, fixed: `Fixed: ${f.avg_queue}`, delta: qDelta },
    { label: "Average waiting time", val: `${q.avg_wait} s`, fixed: `Fixed: ${f.avg_wait} s`, delta: wDelta },
    { label: "Maximum waiting time", val: `${q.max_wait} s`, fixed: `Fixed: ${f.max_wait} s`, delta: mDelta },
    { label: "Completed vehicles", val: `${q.throughput} veh`, fixed: `Fixed: ${f.throughput}`, delta: tDelta }
  ];

  document.getElementById("kpiGrid").innerHTML = kpis.map(k => `
    <div class="kpi-cell">
      <div class="kpi-title">${k.label}</div>
      <div class="kpi-figure mono">${k.val}</div>
      <div class="kpi-compare mono">
        <span>${k.fixed}</span>
        <span class="delta-tag ${k.delta.cls}">${k.delta.text}</span>
      </div>
    </div>
  `).join("");

  document.getElementById("benchmarkTableBody").innerHTML = `
    <tr>
      <td class="metric-name">Average queue length</td>
      <td class="num">${f.avg_queue} veh</td>
      <td class="num"><strong>${q.avg_queue} veh</strong></td>
      <td class="num delta-${qDelta.cls}">${qDelta.text}</td>
    </tr>
    <tr>
      <td class="metric-name">Average waiting time</td>
      <td class="num">${f.avg_wait} s</td>
      <td class="num"><strong>${q.avg_wait} s</strong></td>
      <td class="num delta-${wDelta.cls}">${wDelta.text}</td>
    </tr>
    <tr>
      <td class="metric-name">Maximum waiting time</td>
      <td class="num">${f.max_wait} s</td>
      <td class="num"><strong>${q.max_wait} s</strong></td>
      <td class="num delta-${mDelta.cls}">${mDelta.text}</td>
    </tr>
    <tr>
      <td class="metric-name">Completed vehicles</td>
      <td class="num">${f.throughput} veh</td>
      <td class="num"><strong>${q.throughput} veh</strong></td>
      <td class="num delta-${tDelta.cls}">${tDelta.text}</td>
    </tr>
  `;

  renderComparisonChart(f, q);
  renderLearningChart(rl.training_history || [], f);
  renderTimelineChart(f.timeline, q.timeline);
}

function renderCalibrationCards(calib, cacheBust = false) {
  if (!calib || typeof calib !== "object") return;
  const dirsObj = calib.directions || calib.cameras || calib;
  const dirs = ["North", "South", "East", "West"];
  const hasAny = dirs.some(d => dirsObj[d] || dirsObj[d.toLowerCase()] || dirsObj[d.toUpperCase()]);
  if (!hasAny) return;

  const metaEl = document.getElementById("cv-calibration-meta");
  if (metaEl && calib.model_used) {
    metaEl.textContent = `${calib.model_used} · 300s horizon`;
  }

  const camGrid = document.getElementById("yolo-camera-grid");
  const query = cacheBust ? `?t=${Date.now()}` : "";

  camGrid.innerHTML = dirs.map(dir => {
    const info = dirsObj[dir] || dirsObj[dir.toLowerCase()] || dirsObj[dir.toUpperCase()] || {};
    const b = info.breakdown || info.counts || info.vehicle_counts || {};
    const breakdownEntries = Object.entries(b).filter(([, val]) => Number(val) > 0);
    const sumFromBreakdown = breakdownEntries.reduce((acc, [, val]) => acc + Number(val), 0);

    const rawTotal = Number(info.total_detected ?? info.total_vehicles ?? info.total ?? info.count ?? 0);
    const totalCount = rawTotal > 0 ? rawTotal : sumFromBreakdown;

    const rawQueue = Number(info.stop_line_queue ?? info.stop_line_count ?? info.queue_count ?? info.roi_count ?? info.queue ?? 0);
    const stopLineCount = rawQueue > 0 ? rawQueue : totalCount;

    const vphText = info.calibrated_vph ? ` · ${info.calibrated_vph} veh/h` : "";
    const breakdownText = breakdownEntries.length > 0
      ? breakdownEntries.map(([cls, count]) => `${cls}: ${count}`).join(" · ")
      : "No vehicles detected";
    const feedUrl = info.feed_url || `/static/yolo_feeds/cam_${dir.toLowerCase()}.jpg`;

    return `
      <div class="cam-card">
        <div class="cam-card-head">
          <strong>${dir}</strong>
          <span class="delta-tag neutral mono">${totalCount} veh</span>
        </div>
        <img src="${feedUrl}${query}" alt="${dir} approach detections" />
        <div class="cam-card-body mono">
          <div>${breakdownText}</div>
          <div class="cam-card-sub">Stop-line queue: ${stopLineCount}${vphText}</div>
        </div>
      </div>
    `;
  }).join("");
}

async function refreshDashboard() {
  const res = await fetch("/api/dashboard-data");
  const data = await res.json();
  const rl = data.rl_results;
  const st = data.training_status || { status: "idle" };

  if (data.cv_calibration) {
    renderCalibrationCards(data.cv_calibration, false);
  }

  const btnTrain = document.getElementById("btnTrain");
  const btnRunRl = document.getElementById("btnRunRl");
  const btnReset = document.getElementById("btnReset");
  const statusDot = document.getElementById("statusDot");
  const statusText = document.getElementById("systemStatus");
  const benchSub = document.getElementById("benchmarkSubtitle");

  if (st.status === "running") {
    statusDot.className = "status-dot";
    statusText.textContent = `Training (${st.current_episode || 0}/${st.total_episodes || 15})`;
    benchSub.textContent = "Training in progress";
    btnTrain.disabled = true;
    btnRunRl.disabled = true;
    btnReset.disabled = true;
    showBanner(st.message || "Training Q-learning agent...", "active-train");
    renderLearningChart(st.partial_history || [], st.fixed_baseline || null);
    startPolling();
    return;
  }

  stopPolling();
  btnTrain.disabled = false;
  btnReset.disabled = false;

  if (rl && data.has_model) {
    statusDot.className = "status-dot ready";
    statusText.textContent = "Model ready";
    benchSub.textContent = "30s/30s fixed cycle vs. greedy Q-table (ε = 0.00)";
    btnTrain.className = "";
    btnTrain.textContent = "Retrain Q-learning";
    btnRunRl.className = "primary";
    btnRunRl.disabled = false;
    applyTrainedResults(rl);
    if (st.status === "completed") {
      showBanner(st.message, "done");
    } else {
      hideBanner();
    }
  } else {
    latestResults = null;
    statusDot.className = "status-dot";
    statusText.textContent = "Untrained";
    benchSub.textContent = "No trained Q-table found in models/q_table.pkl";
    btnTrain.className = "primary";
    btnTrain.textContent = "Train Q-learning (15 episodes)";
    btnRunRl.className = "";
    btnRunRl.disabled = true;
    renderBlankSlate();
    renderLearningChart([], null);
  }
}

function startPolling() {
  if (!pollTimer) {
    pollTimer = setInterval(refreshDashboard, 1000);
  }
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function startTraining() {
  latestResults = null;
  renderBlankSlate();
  renderLearningChart([], null);
  showBanner("Starting headless SUMO training...", "active-train");
  const res = await fetch("/api/train", { method: "POST" });
  const data = await res.json();
  showBanner(data.message, "active-train");
  startPolling();
}

async function resetModel() {
  const res = await fetch("/api/reset", { method: "POST" });
  const data = await res.json();
  if (res.ok) {
    await refreshDashboard();
    showBanner(data.message);
  } else {
    showBanner(data.message, "error");
  }
}

async function launchSumo(mode) {
  showBanner("Launching SUMO GUI window...");
  const res = await fetch("/api/launch-sumo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode })
  });
  const data = await res.json();
  showBanner(data.message, res.ok ? "done" : "error");
}

function renderRealisticComparisonChart(f, r) {
  const fWait = Number(f.avg_wait ?? f.avg_waiting_time_sec ?? 0);
  const rWait = Number(r.avg_wait ?? r.avg_waiting_time_sec ?? 0);
  const fQueue = Number(f.avg_queue ?? f.avg_queue_length ?? 0);
  const rQueue = Number(r.avg_queue ?? r.avg_queue_length ?? 0);
  const fMax = f.max_wait ?? f.max_waiting_time_sec;
  const rMax = r.max_wait ?? r.max_waiting_time_sec;

  const hasMax = typeof fMax === "number" && typeof rMax === "number";
  const labels = hasMax
    ? ["Avg queue (veh)", "Avg wait (s)", "Max wait (s)"]
    : ["Avg queue (veh)", "Avg wait (s)"];
  const fixedData = hasMax ? [fQueue, fWait, fMax] : [fQueue, fWait];
  const rlData = hasMax ? [rQueue, rWait, rMax] : [rQueue, rWait];

  if (realisticComparisonChartInstance) {
    realisticComparisonChartInstance.data.labels = labels;
    realisticComparisonChartInstance.data.datasets[0].data = fixedData;
    realisticComparisonChartInstance.data.datasets[1].data = rlData;
    realisticComparisonChartInstance.update("none");
    return;
  }

  realisticComparisonChartInstance = new Chart(document.getElementById("realisticComparisonChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Fixed-time (30s/30s)",
          data: fixedData,
          backgroundColor: COLORS.fixedBar,
          borderRadius: 3
        },
        {
          label: "YOLO26s + Q-learning",
          data: rlData,
          backgroundColor: COLORS.rl,
          borderRadius: 3
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: COLORS.grid }, beginAtZero: true }
      }
    }
  });
}

function renderRealisticTrajectoryChart(f, r, logs) {
  if (realisticTrajectoryChartInstance) {
    realisticTrajectoryChartInstance.destroy();
    realisticTrajectoryChartInstance = null;
  }

  const ctx = document.getElementById("realisticTrajectoryChart");
  const titleEl = document.getElementById("realisticTrajectoryTitle");
  const subEl = document.getElementById("realisticTrajectorySub");

  if (f.timeline && f.timeline.length && r.timeline && r.timeline.length) {
    titleEl.textContent = "Queue trajectory (300s)";
    subEl.textContent = "Fixed-time vs. YOLO26s + RL";

    realisticTrajectoryChartInstance = new Chart(ctx, {
      type: "line",
      data: {
        labels: f.timeline.map(pt => `${pt.time}s`),
        datasets: [
          {
            label: "Fixed-time (30s/30s)",
            data: f.timeline.map(pt => pt.queue),
            borderColor: COLORS.fixed,
            borderWidth: 1.8,
            borderDash: [5, 4],
            pointRadius: 1.5,
            tension: 0.2
          },
          {
            label: "YOLO26s + Q-learning",
            data: r.timeline.map(pt => pt.queue),
            borderColor: COLORS.rl,
            backgroundColor: COLORS.rlFill,
            borderWidth: 2,
            pointRadius: 2,
            tension: 0.2,
            fill: true
          }
        ]
      },
      options: {
        responsive: true,
        plugins: { legend: { position: "bottom" } },
        scales: {
          x: { grid: { display: false } },
          y: { grid: { color: COLORS.grid }, beginAtZero: true }
        }
      }
    });
    return;
  }

  titleEl.textContent = "Q-value & congestion trace (300s)";
  subEl.textContent = "Q(Keep) vs. Q(Switch) and congestion sum";

  const labels = (logs || []).map(item => `${item.time ?? item.second ?? item.step ?? "—"}s`);
  const qKeepSeries = (logs || []).map(item => Number(item.q_keep ?? 0));
  const qSwitchSeries = (logs || []).map(item => Number(item.q_switch ?? 0));
  const congestionSeries = (logs || []).map(item => {
    if (Array.isArray(item.state) && item.state.length >= 4) {
      return Number(item.state[0]) + Number(item.state[1]) + Number(item.state[2]) + Number(item.state[3]);
    }
    return 0;
  });

  realisticTrajectoryChartInstance = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Q(Keep phase)",
          data: qKeepSeries,
          borderColor: COLORS.rl,
          borderWidth: 2,
          pointRadius: 2,
          tension: 0.2,
          yAxisID: "y"
        },
        {
          label: "Q(Switch phase)",
          data: qSwitchSeries,
          borderColor: COLORS.amber,
          borderWidth: 1.8,
          borderDash: [5, 3],
          pointRadius: 2,
          tension: 0.2,
          yAxisID: "y"
        },
        {
          label: "Congestion level (N+S+E+W)",
          data: congestionSeries,
          borderColor: COLORS.fixedLight,
          backgroundColor: "rgba(148, 163, 184, 0.14)",
          borderWidth: 1.2,
          pointRadius: 0,
          tension: 0.2,
          fill: true,
          yAxisID: "y1"
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: {
          type: "linear",
          position: "left",
          grid: { color: COLORS.grid },
          title: { display: true, text: "Q-value" }
        },
        y1: {
          type: "linear",
          position: "right",
          grid: { drawOnChartArea: false },
          beginAtZero: true,
          suggestedMax: 8,
          title: { display: true, text: "Congestion score" }
        }
      }
    }
  });
}

async function runRealisticBenchmark(openGui) {
  const banner = document.getElementById("cv-status-banner");
  const btnH = document.getElementById("btn-run-headless");
  const btnG = document.getElementById("btn-run-gui");

  btnH.disabled = true;
  btnG.disabled = true;
  banner.style.display = "block";
  banner.className = "banner-box active-train";
  banner.textContent = openGui
    ? "Running YOLO26s calibration on four frames and opening SUMO GUI..."
    : "Running YOLO26s calibration and 300s fixed-time vs. Q-learning comparison...";

  try {
    const resp = await fetch("/api/run-realistic-sumo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gui: openGui })
    });
    const data = await resp.json();

    if (!resp.ok) {
      throw new Error(data.error || data.message || "Failed to run SUMO benchmark.");
    }

    const calib = data.calibration
      || data.cv_calibration
      || (data.rl && data.rl.cv_calibration)
      || (data.rl_results && data.rl_results.cv_calibration)
      || {};

    renderCalibrationCards(calib, true);

    const resultsPanel = document.getElementById("realistic-results-panel");
    const f = data.fixed_metrics || data.fixed || (data.results && data.results.fixed) || null;
    const r = data.rl_metrics || data.rl || (data.results && data.results.rl) || null;

    if (f && r) {
      resultsPanel.style.display = "grid";

      const fWait = Number(f.avg_wait ?? f.avg_waiting_time_sec ?? 0);
      const rWait = Number(r.avg_wait ?? r.avg_waiting_time_sec ?? 0);
      const fQueue = Number(f.avg_queue ?? f.avg_queue_length ?? 0);
      const rQueue = Number(r.avg_queue ?? r.avg_queue_length ?? 0);
      const fMax = f.max_wait ?? f.max_waiting_time_sec;
      const rMax = r.max_wait ?? r.max_waiting_time_sec;
      const fThru = Number(f.throughput ?? f.total_simulated_vehicles ?? 0);
      const rThru = Number(r.throughput ?? r.total_simulated_vehicles ?? 0);

      const waitDelta = formatDelta(fWait, rWait);
      const queueDelta = formatDelta(fQueue, rQueue);
      const thruDelta = formatThroughputDelta(fThru, rThru);

      let maxWaitRow = "";
      if (typeof fMax === "number" && typeof rMax === "number") {
        const maxDelta = formatDelta(fMax, rMax);
        maxWaitRow = `
          <tr>
            <td class="metric-name">Maximum waiting time</td>
            <td class="num">${fMax} s</td>
            <td class="num"><strong>${rMax} s</strong></td>
            <td class="num delta-${maxDelta.cls}">${maxDelta.text}</td>
          </tr>
        `;
      }

      document.getElementById("realistic-metrics-tbody").innerHTML = `
        <tr>
          <td class="metric-name">Average waiting time</td>
          <td class="num">${fWait} s</td>
          <td class="num"><strong>${rWait} s</strong></td>
          <td class="num delta-${waitDelta.cls}">${waitDelta.text}</td>
        </tr>
        <tr>
          <td class="metric-name">Average queue length</td>
          <td class="num">${fQueue} veh</td>
          <td class="num"><strong>${rQueue} veh</strong></td>
          <td class="num delta-${queueDelta.cls}">${queueDelta.text}</td>
        </tr>
        ${maxWaitRow}
        <tr>
          <td class="metric-name">Completed vehicles</td>
          <td class="num">${fThru} veh</td>
          <td class="num"><strong>${rThru} veh</strong></td>
          <td class="num delta-${thruDelta.cls}">${thruDelta.text}</td>
        </tr>
      `;

      const vTypes = calib.vehicle_mix || r.vehicle_types || r.simulated_vehicle_types || {};
      const vBox = document.getElementById("sim-vehicle-types-box");
      const chips = Object.entries(vTypes)
        .map(([k, v]) => `<span class="veh-chip">${k}: <strong>${v}</strong></span>`)
        .join("");
      vBox.innerHTML = chips ? `<span class="veh-chip-label">Vehicle mix:</span>${chips}` : "";

      const logs = r.decision_logs || data.decision_logs || [];
      const logBody = document.getElementById("decision-logs-tbody");
      if (logs.length > 0) {
        logBody.innerHTML = logs.map(item => {
          const stateStr = Array.isArray(item.state) ? `(${item.state.join(",")})` : (item.state || "—");
          const qKeep = item.q_keep !== undefined ? Number(item.q_keep).toFixed(2) : "—";
          const qSwitch = item.q_switch !== undefined ? Number(item.q_switch).toFixed(2) : "—";
          const isSwitch = item.action === 1 || String(item.action).toUpperCase().includes("SWITCH");
          return `
            <tr>
              <td>${item.time ?? item.second ?? item.step ?? "—"}s</td>
              <td>${stateStr}</td>
              <td class="num">${qKeep} / ${qSwitch}</td>
              <td class="num">
                <span class="delta-tag ${isSwitch ? "amber" : "neutral"}">${isSwitch ? "Switch" : "Keep"}</span>
              </td>
            </tr>
          `;
        }).join("");
      } else {
        logBody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--ink-muted);">No decision logs recorded.</td></tr>`;
      }

      document.getElementById("realistic-charts-panel").style.display = "grid";
      renderRealisticComparisonChart(f, r);
      renderRealisticTrajectoryChart(f, r, logs);
    }

    banner.className = "banner-box done";
    banner.textContent = openGui
      ? "Calibration finished and SUMO GUI launched."
      : "Calibration and 300s SUMO benchmark complete.";
  } catch (err) {
    banner.className = "banner-box error";
    banner.textContent = "Error: " + err.message;
  } finally {
    btnH.disabled = false;
    btnG.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", refreshDashboard);
