let learningChartInstance = null;
let timelineChartInstance = null;
let comparisonChartInstance = null;
let realisticComparisonChartInstance = null;
let realisticTrajectoryChartInstance = null;
let pollTimer = null;
let latestResults = null;
let activeTimelineMetric = "queue";

Chart.defaults.font.family = "'IBM Plex Mono', monospace";
Chart.defaults.font.size = 11;
Chart.defaults.color = "#52525b";

function showBanner(msg, type = "") {
  const el = document.getElementById("statusBanner");
  el.textContent = "> " + msg;
  el.className = "banner-box mono " + type;
  el.style.display = "block";
}

function pctReduction(fixedVal, rlVal) {
  if (!fixedVal || fixedVal === 0) return "0.0%";
  const diff = ((fixedVal - rlVal) / fixedVal) * 100;
  return diff >= 0 ? `-${diff.toFixed(1)}%` : `+${Math.abs(diff).toFixed(1)}%`;
}

function renderBlankSlate() {
  const blanks = [
    { label: "Average Queue Length", sub: "Fixed: --" },
    { label: "Average Waiting Time", sub: "Fixed: --" },
    { label: "Maximum Waiting Time", sub: "Fixed: --" },
    { label: "Intersection Throughput", sub: "Fixed: --" }
  ];

  document.getElementById("kpiGrid").innerHTML = blanks.map(k => `
    <div class="kpi-cell">
      <div class="kpi-title">${k.label}</div>
      <div class="kpi-figure mono empty">--</div>
      <div class="kpi-compare mono">
        <span>${k.sub}</span>
        <span class="delta-tag neutral">UNTRAINED</span>
      </div>
    </div>
  `).join("");

  document.getElementById("benchmarkTableBody").innerHTML = `
    <tr><td style="font-family: 'IBM Plex Sans', sans-serif;">Average Queue Length</td><td class="num">--</td><td class="num">--</td><td class="num">--</td></tr>
    <tr><td style="font-family: 'IBM Plex Sans', sans-serif;">Average Waiting Time</td><td class="num">--</td><td class="num">--</td><td class="num">--</td></tr>
    <tr><td style="font-family: 'IBM Plex Sans', sans-serif;">Maximum Waiting Time</td><td class="num">--</td><td class="num">--</td><td class="num">--</td></tr>
    <tr><td style="font-family: 'IBM Plex Sans', sans-serif;">Completed Vehicles</td><td class="num">--</td><td class="num">--</td><td class="num">--</td></tr>
  `;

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
      labels: ["Avg Queue (cars)", "Avg Wait (s)", "Max Wait (s)"],
      datasets: [
        {
          label: "Fixed-Time (30s/30s)",
          data: fixedData,
          backgroundColor: "#a1a1aa",
          borderRadius: 1
        },
        {
          label: "Q-Learning Adaptive",
          data: rlData,
          backgroundColor: "#15803d",
          borderRadius: 1
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: "#eceae3" }, beginAtZero: true }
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
          label: "Q-Learning Avg Wait (s)",
          data: waitSeries,
          borderColor: "#18181b",
          backgroundColor: "rgba(24, 24, 27, 0.06)",
          borderWidth: 2,
          pointRadius: 3,
          tension: 0.15,
          fill: true
        },
        {
          label: "Fixed-Time Avg Wait (s)",
          data: fixedWaitSeries,
          borderColor: "#b91c1c",
          borderWidth: 2,
          borderDash: [6, 4],
          pointRadius: 0,
          tension: 0
        },
        {
          label: "Q-Learning Avg Queue (cars)",
          data: queueSeries,
          borderColor: "#15803d",
          borderWidth: 2,
          pointRadius: 3,
          tension: 0.15
        },
        {
          label: "Fixed-Time Avg Queue (cars)",
          data: fixedQueueSeries,
          borderColor: "#71717a",
          borderWidth: 1.8,
          borderDash: [4, 4],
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
        y: { grid: { color: "#eceae3" }, beginAtZero: true }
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

  const unitLabel = activeTimelineMetric === "queue" ? "Stopped Cars" : "Avg Wait (s)";

  if (timelineChartInstance) {
    timelineChartInstance.data.labels = labels;
    timelineChartInstance.data.datasets[0].label = `Fixed-Time (30s/30s) — ${unitLabel}`;
    timelineChartInstance.data.datasets[0].data = fixedSeries;
    timelineChartInstance.data.datasets[1].label = `Q-Learning Adaptive — ${unitLabel}`;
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
          label: `Fixed-Time (30s/30s) — ${unitLabel}`,
          data: fixedSeries,
          borderColor: "#b91c1c",
          backgroundColor: "rgba(185, 28, 28, 0.06)",
          borderWidth: 2,
          pointRadius: 2,
          tension: 0.2,
          fill: true
        },
        {
          label: `Q-Learning Adaptive — ${unitLabel}`,
          data: rlSeries,
          borderColor: "#15803d",
          backgroundColor: "rgba(21, 128, 61, 0.08)",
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
        y: { grid: { color: "#eceae3" }, beginAtZero: true }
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

  const kpis = [
    {
      label: "Average Queue Length",
      val: `${q.avg_queue} cars`,
      fixed: `Fixed: ${f.avg_queue} cars`,
      delta: pctReduction(f.avg_queue, q.avg_queue)
    },
    {
      label: "Average Waiting Time",
      val: `${q.avg_wait} s`,
      fixed: `Fixed: ${f.avg_wait} s`,
      delta: pctReduction(f.avg_wait, q.avg_wait)
    },
    {
      label: "Maximum Waiting Time",
      val: `${q.max_wait} s`,
      fixed: `Fixed: ${f.max_wait} s`,
      delta: pctReduction(f.max_wait, q.max_wait)
    },
    {
      label: "Intersection Throughput",
      val: `${q.throughput} veh`,
      fixed: `Fixed: ${f.throughput} veh`,
      delta: "100% Served"
    }
  ];

  document.getElementById("kpiGrid").innerHTML = kpis.map(k => `
    <div class="kpi-cell">
      <div class="kpi-title">${k.label}</div>
      <div class="kpi-figure mono">${k.val}</div>
      <div class="kpi-compare mono">
        <span>${k.fixed}</span>
        <span class="delta-tag">${k.delta}</span>
      </div>
    </div>
  `).join("");

  document.getElementById("benchmarkTableBody").innerHTML = `
    <tr>
      <td style="font-family: 'IBM Plex Sans', sans-serif;">Average Queue Length</td>
      <td class="num">${f.avg_queue} cars</td>
      <td class="num"><strong>${q.avg_queue} cars</strong></td>
      <td class="num" style="color: var(--signal-green); font-weight: 600;">${pctReduction(f.avg_queue, q.avg_queue)}</td>
    </tr>
    <tr>
      <td style="font-family: 'IBM Plex Sans', sans-serif;">Average Waiting Time</td>
      <td class="num">${f.avg_wait} s</td>
      <td class="num"><strong>${q.avg_wait} s</strong></td>
      <td class="num" style="color: var(--signal-green); font-weight: 600;">${pctReduction(f.avg_wait, q.avg_wait)}</td>
    </tr>
    <tr>
      <td style="font-family: 'IBM Plex Sans', sans-serif;">Maximum Waiting Time</td>
      <td class="num">${f.max_wait} s</td>
      <td class="num"><strong>${q.max_wait} s</strong></td>
      <td class="num" style="color: var(--signal-green); font-weight: 600;">${pctReduction(f.max_wait, q.max_wait)}</td>
    </tr>
    <tr>
      <td style="font-family: 'IBM Plex Sans', sans-serif;">Completed Vehicles</td>
      <td class="num">${f.throughput} veh</td>
      <td class="num"><strong>${q.throughput} veh</strong></td>
      <td class="num">0.0%</td>
    </tr>
  `;

  renderComparisonChart(f, q);
  renderLearningChart(rl.training_history || [], f);
  renderTimelineChart(f.timeline, q.timeline);
}

async function refreshDashboard() {
  const res = await fetch("/api/dashboard-data");
  const data = await res.json();
  const rl = data.rl_results;
  const st = data.training_status || { status: "idle" };

  const btnTrain = document.getElementById("btnTrain");
  const btnRunRl = document.getElementById("btnRunRl");
  const btnReset = document.getElementById("btnReset");
  const statusDot = document.getElementById("statusDot");
  const statusText = document.getElementById("systemStatus");
  const benchSub = document.getElementById("benchmarkSubtitle");

  if (st.status === "running") {
    statusDot.className = "status-dot";
    statusText.textContent = `TRAINING (${st.current_episode || 0}/${st.total_episodes || 15})`;
    benchSub.textContent = "TRAINING IN PROGRESS • UPDATING LIVE EPISODES";
    btnTrain.disabled = true;
    btnRunRl.disabled = true;
    btnReset.disabled = true;
    showBanner(st.message || "Training Q-Learning agent...", "active-train");
    renderLearningChart(st.partial_history || [], st.fixed_baseline || null);
    startPolling();
    return;
  }

  stopPolling();
  btnTrain.disabled = false;
  btnReset.disabled = false;

  if (rl && data.has_model) {
    statusDot.className = "status-dot ready";
    statusText.textContent = "Q-TABLE LOADED // READY";
    benchSub.textContent = "BASELINE: 30S FIXED CYCLE VS. TRAINED Q-TABLE (ε = 0.00)";
    btnTrain.className = "";
    btnTrain.textContent = "Retrain Q-Learning Agent";
    btnRunRl.className = "primary";
    btnRunRl.disabled = false;
    applyTrainedResults(rl);
    if (st.status === "completed") {
      showBanner(st.message, "done");
    }
  } else {
    latestResults = null;
    statusDot.className = "status-dot";
    statusText.textContent = "UNTRAINED // BLANK SLATE";
    benchSub.textContent = "NO TRAINED Q-TABLE FOUND • TRAIN VIA WEB OR VS CODE";
    btnTrain.className = "primary";
    btnTrain.textContent = "Train Q-Learning Agent (15 Episodes)";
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
  showBanner("Launching headless SUMO training pipeline...", "active-train");
  const res = await fetch("/api/train", { method: "POST" });
  const data = await res.json();
  showBanner(data.message, "active-train");
  startPolling();
}

async function resetModel() {
  const res = await fetch("/api/reset", { method: "POST" });
  const data = await res.json();
  if (res.ok) {
    showBanner(data.message);
    await refreshDashboard();
  } else {
    showBanner(data.message, "active-train");
  }
}

async function launchSumo(mode) {
  showBanner("Starting SUMO GUI process. Check the Windows taskbar if the window opens behind the browser.");
  const res = await fetch("/api/launch-sumo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode })
  });
  const data = await res.json();
  showBanner(data.message, res.ok ? "done" : "active-train");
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
    ? ["Avg Queue (veh)", "Avg Wait (s)", "Max Wait (s)"]
    : ["Avg Queue (veh)", "Avg Wait (s)"];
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
          label: "Fixed-Time (30s/30s)",
          data: fixedData,
          backgroundColor: "#a1a1aa",
          borderRadius: 1
        },
        {
          label: "YOLO26s + Q-Learning",
          data: rlData,
          backgroundColor: "#15803d",
          borderRadius: 1
        }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: "#eceae3" }, beginAtZero: true }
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

  // Mode 1: Jika backend menyediakan array timeline Fixed vs RL
  if (f.timeline && f.timeline.length && r.timeline && r.timeline.length) {
    titleEl.textContent = "Trajektori Antrean Simulasi (300s)";
    subEl.textContent = "FIXED-TIME VS. YOLO + Q-LEARNING";

    realisticTrajectoryChartInstance = new Chart(ctx, {
      type: "line",
      data: {
        labels: f.timeline.map(pt => `${pt.time}s`),
        datasets: [
          {
            label: "Fixed-Time (30s/30s) — Antrean",
            data: f.timeline.map(pt => pt.queue),
            borderColor: "#b91c1c",
            backgroundColor: "rgba(185, 28, 28, 0.06)",
            borderWidth: 2,
            pointRadius: 2,
            tension: 0.2,
            fill: true
          },
          {
            label: "YOLO + Q-Learning — Antrean",
            data: r.timeline.map(pt => pt.queue),
            borderColor: "#15803d",
            backgroundColor: "rgba(21, 128, 61, 0.08)",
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
          y: { grid: { color: "#eceae3" }, beginAtZero: true }
        }
      }
    });
    return;
  }

  // Mode 2: Plot langsung dari log evaluasi Q-Table tiap 10 detik
  titleEl.textContent = "Dinamika Keputusan Q-Table & Kepadatan (300s)";
  subEl.textContent = "Q(KEEP) VS Q(SWITCH) • SKOR KEPADATAN 4 JALUR";

  const labels = (logs || []).map(item => `${item.time ?? item.second ?? item.step ?? "--"}s`);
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
          label: "Q(Keep Phase)",
          data: qKeepSeries,
          borderColor: "#15803d",
          borderWidth: 2,
          pointRadius: 2,
          tension: 0.2,
          yAxisID: "y"
        },
        {
          label: "Q(Switch Phase)",
          data: qSwitchSeries,
          borderColor: "#b45309",
          borderWidth: 2,
          borderDash: [5, 3],
          pointRadius: 2,
          tension: 0.2,
          yAxisID: "y"
        },
        {
          label: "Total Level Kepadatan (N+S+E+W)",
          data: congestionSeries,
          borderColor: "#71717a",
          backgroundColor: "rgba(113, 113, 122, 0.12)",
          borderWidth: 1.5,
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
          grid: { color: "#eceae3" },
          title: { display: true, text: "Q-Value" }
        },
        y1: {
          type: "linear",
          position: "right",
          grid: { drawOnChartArea: false },
          beginAtZero: true,
          suggestedMax: 8,
          title: { display: true, text: "Skor Kepadatan (0–8)" }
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
  banner.className = "banner-box mono active-train";
  banner.textContent = openGui
    ? "> Tahap 1/2: Menjalankan YOLO train-3 pada 4 gambar persimpangan & membuka jendela SUMO-GUI..."
    : "> Sedang berjalan: YOLO train-3 mendeteksi kendaraan nyata & mensimulasikan 300 detik Fixed-Time vs Q-Learning di SUMO...";

  try {
    const resp = await fetch("/api/run-realistic-sumo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gui: openGui })
    });
    const data = await resp.json();

    if (!resp.ok) {
      throw new Error(data.error || data.message || "Gagal menjalankan simulasi SUMO.");
    }

    const calib = data.calibration
      || data.cv_calibration
      || (data.rl && data.rl.cv_calibration)
      || (data.rl_results && data.rl_results.cv_calibration)
      || {};
    const dirsObj = calib.directions || calib.cameras || calib;

    // 1. Render 4 Gambar Hasil Deteksi YOLO
    const camGrid = document.getElementById("yolo-camera-grid");
    camGrid.innerHTML = "";
    const dirs = ["North", "South", "East", "West"];
    const ts = Date.now();

    dirs.forEach((dir) => {
      const info = dirsObj[dir]
        || dirsObj[dir.toLowerCase()]
        || dirsObj[dir.toUpperCase()]
        || {};
      const b = info.breakdown || info.counts || info.vehicle_counts || {};

      const breakdownEntries = Object.entries(b).filter(([, val]) => Number(val) > 0);
      const sumFromBreakdown = breakdownEntries.reduce((acc, [, val]) => acc + Number(val), 0);

      const rawTotal = Number(info.total_vehicles ?? info.total ?? info.count ?? 0);
      const totalCount = rawTotal > 0 ? rawTotal : sumFromBreakdown;

      const rawRoi = Number(info.stop_line_count ?? info.queue_count ?? info.roi_count ?? info.queue ?? 0);
      const stopLineCount = rawRoi > 0 ? rawRoi : totalCount;

      const breakdownText = breakdownEntries.length > 0
        ? breakdownEntries.map(([cls, count]) => `${cls}: ${count}`).join(" • ")
        : "Tidak ada kendaraan terdeteksi";

      camGrid.innerHTML += `
        <div class="cam-card">
          <div class="cam-card-head mono">
            <strong>CAM_${dir.toUpperCase()}</strong>
            <span class="delta-tag">${totalCount} VEH (ROI: ${stopLineCount})</span>
          </div>
          <img src="/static/yolo_feeds/cam_${dir.toLowerCase()}.jpg?t=${ts}" alt="Deteksi YOLO ${dir}" />
          <div class="cam-card-body mono">${breakdownText}</div>
        </div>
      `;
    });

    // 2. Render Perbandingan Metrik Realistis & Log Keputusan Q-Table
    const resultsPanel = document.getElementById("realistic-results-panel");
    const f = data.fixed_metrics || data.fixed || (data.results && data.results.fixed) || null;
    const r = data.rl_metrics || data.rl || (data.results && data.results.rl) || null;

    if (f && r) {
      resultsPanel.style.display = "grid";

      const fWait = Number(f.avg_wait ?? f.avg_waiting_time_sec ?? 0);
      const rWait = Number(r.avg_wait ?? r.avg_waiting_time_sec ?? 0);
      const fQueue = Number(f.avg_queue ?? f.avg_queue_length ?? 0);
      const rQueue = Number(r.avg_queue ?? r.avg_queue_length ?? 0);
      const fMax = f.max_wait ?? f.max_waiting_time_sec ?? "--";
      const rMax = r.max_wait ?? r.max_waiting_time_sec ?? "--";
      const fThru = Number(f.throughput ?? f.total_simulated_vehicles ?? 0);
      const rThru = Number(r.throughput ?? r.total_simulated_vehicles ?? 0);

      const waitDelta = pctReduction(fWait, rWait);
      const queueDelta = pctReduction(fQueue, rQueue);
      const waitColor = rWait <= fWait ? "var(--signal-green)" : "var(--signal-red)";
      const queueColor = rQueue <= fQueue ? "var(--signal-green)" : "var(--signal-red)";

      const maxWaitRow = (typeof fMax === "number" && typeof rMax === "number")
        ? `<tr>
            <td style="font-family: 'IBM Plex Sans', sans-serif;">Maximum Waiting Time</td>
            <td class="num">${fMax} s</td>
            <td class="num"><strong>${rMax} s</strong></td>
            <td class="num" style="color: ${rMax <= fMax ? "var(--signal-green)" : "var(--signal-red)"}; font-weight: 600;">${pctReduction(fMax, rMax)}</td>
          </tr>`
        : "";

      document.getElementById("realistic-metrics-tbody").innerHTML = `
        <tr>
          <td style="font-family: 'IBM Plex Sans', sans-serif;">Average Waiting Time</td>
          <td class="num">${fWait} s</td>
          <td class="num"><strong>${rWait} s</strong></td>
          <td class="num" style="color: ${waitColor}; font-weight: 600;">${waitDelta}</td>
        </tr>
        <tr>
          <td style="font-family: 'IBM Plex Sans', sans-serif;">Average Queue Length</td>
          <td class="num">${fQueue} veh</td>
          <td class="num"><strong>${rQueue} veh</strong></td>
          <td class="num" style="color: ${queueColor}; font-weight: 600;">${queueDelta}</td>
        </tr>
        ${maxWaitRow}
        <tr>
          <td style="font-family: 'IBM Plex Sans', sans-serif;">Completed Vehicles</td>
          <td class="num">${fThru} veh</td>
          <td class="num"><strong>${rThru} veh</strong></td>
          <td class="num">100% Served</td>
        </tr>
      `;

      const vTypes = calib.vehicle_mix || r.vehicle_types || r.simulated_vehicle_types || {};
      const vBox = document.getElementById("sim-vehicle-types-box");
      const chips = Object.entries(vTypes).map(([k, v]) => `<span class="veh-chip">${k}: <strong>${v}</strong></span>`).join("");
      vBox.innerHTML = chips ? `<span style="color: var(--ink-muted); font-size: 11px; align-self: center;">PROFIL ARUS:</span> ${chips}` : "";

      const logs = r.decision_logs || data.decision_logs || [];
      const logBody = document.getElementById("decision-logs-tbody");
      if (logs.length > 0) {
        logBody.innerHTML = logs.map(item => {
          const stateStr = Array.isArray(item.state) ? `(${item.state.join(",")})` : (item.state || "--");
          const qKeep = item.q_keep !== undefined ? Number(item.q_keep).toFixed(2) : "--";
          const qSwitch = item.q_switch !== undefined ? Number(item.q_switch).toFixed(2) : "--";
          const isSwitch = item.action === 1 || String(item.action).toUpperCase().includes("SWITCH");
          return `
            <tr>
              <td>${item.time ?? item.second ?? item.step ?? "--"}s</td>
              <td>${stateStr}</td>
              <td class="num">${qKeep} / ${qSwitch}</td>
              <td class="num">
                <span class="delta-tag ${isSwitch ? "amber" : ""}">${isSwitch ? "SWITCH" : "KEEP"}</span>
              </td>
            </tr>
          `;
        }).join("");
      } else {
        logBody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--ink-muted);">Tidak ada log keputusan tercatat.</td></tr>`;
      }

      document.getElementById("realistic-charts-panel").style.display = "grid";
      renderRealisticComparisonChart(f, r);
      renderRealisticTrajectoryChart(f, r, logs);
    }

    banner.className = "banner-box mono done";
    banner.textContent = openGui
      ? "> Selesai: 4 feed kamera YOLO berhasil dikalibrasi dan SUMO-GUI telah diluncurkan."
      : "> Selesai: Kalibrasi YOLO train-3 dan simulasi perbandingan 300s SUMO berhasil dijalankan.";
  } catch (err) {
    banner.className = "banner-box mono active-train";
    banner.textContent = "> Error: " + err.message;
  } finally {
    btnH.disabled = false;
    btnG.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", refreshDashboard);
