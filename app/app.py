import os
import json
import subprocess
import sys
from pathlib import Path
from flask import Flask, jsonify, render_template, request

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from src.paths import Q_TABLE_PATH, RESULTS_PATH, STATIC_DIR, STATUS_PATH, TEMPLATES_DIR

app = Flask(
    __name__,
    template_folder=str(TEMPLATES_DIR),
    static_folder=str(STATIC_DIR),
)

from src.paths import (
    Q_TABLE_PATH,
    REALISTIC_SUMMARY_PATH,
    RESULTS_PATH,
    STATIC_DIR,
    STATUS_PATH,
    TEMPLATES_DIR,
)

def read_json(path, default=None):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/dashboard-data")
def dashboard_data():
    status_obj = read_json(STATUS_PATH, {"status": "idle", "message": "Untrained."})
    return jsonify(
        {
            "rl_results": read_json(RESULTS_PATH),
            "has_model": Q_TABLE_PATH.exists(),
            "training_status": status_obj,
            "cv_calibration": read_json(REALISTIC_SUMMARY_PATH),
        }
    )


@app.route("/api/train", methods=["POST"])
def start_training():
    current = read_json(STATUS_PATH, {})
    if current.get("status") == "running":
        return jsonify({"status": "running", "message": "Training is already running."})

    # Clear previous results so the dashboard shows live progress from a clean state
    if Q_TABLE_PATH.exists():
        Q_TABLE_PATH.unlink()
    if RESULTS_PATH.exists():
        RESULTS_PATH.unlink()

    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(
        json.dumps(
            {
                "status": "running",
                "message": "Initializing SUMO environment and running Fixed-Time baseline...",
                "current_episode": 0,
                "total_episodes": 15,
                "partial_history": [],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    subprocess.Popen(
        [sys.executable, str(PROJECT_ROOT / "src" / "train_and_compare.py"), "--no-gui"],
        cwd=str(PROJECT_ROOT),
    )
    return jsonify({"status": "ok", "message": "Started Q-Learning training (15 episodes)."})


@app.route("/api/reset", methods=["POST"])
def reset_model():
    current = read_json(STATUS_PATH, {})
    if current.get("status") == "running":
        return jsonify({"status": "error", "message": "Cannot reset while training is in progress."}), 409

    if Q_TABLE_PATH.exists():
        Q_TABLE_PATH.unlink()
    if RESULTS_PATH.exists():
        RESULTS_PATH.unlink()

    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(
        json.dumps({"status": "idle", "message": "Model cleared. System is in an untrained blank slate."}, indent=2),
        encoding="utf-8",
    )
    return jsonify({"status": "ok", "message": "Model reset to untrained blank slate."})


@app.route("/api/launch-sumo", methods=["POST"])
def launch_sumo():
    payload = request.get_json(silent=True) or {}
    mode = payload.get("mode", "rl")
    if mode not in ("rl", "fixed"):
        return jsonify({"status": "error", "message": "Invalid simulation mode."}), 400

    if mode == "rl" and not Q_TABLE_PATH.exists():
        return jsonify({"status": "error", "message": "Train the Q-Learning agent first before launching the RL simulation."}), 400

    subprocess.Popen([sys.executable, str(PROJECT_ROOT / "scripts" / "run_demo.py"), mode], cwd=str(PROJECT_ROOT))
    labels = {
        "rl": "Trained Q-Learning Adaptive Controller",
        "fixed": "Conventional Fixed-Time Controller (30s/30s)",
    }
    return jsonify({"status": "ok", "message": f"Launched SUMO GUI: {labels[mode]}"})

# --- TAMBAHAN INTEGRASI YOLO + REALISTIC SUMO DIGITAL TWIN ---
from src.yolo_to_sumo_generator import analyze_cctv_and_generate_routes
from src.realistic_cv_sumo_runner import run_realistic_simulation


@app.route("/api/cv-calibrate", methods=["POST"])
def api_cv_calibrate():
    """Menjalankan YOLO train-3 pada 4 kamera persimpangan & membuat rute SUMO baru."""
    summary = analyze_cctv_and_generate_routes()
    return jsonify({"status": "ok", "calibration": summary})


@app.route("/api/run-realistic-sumo", methods=["POST"])
def api_run_realistic_sumo():
    """Menjalankan perbandingan Fixed-Time vs YOLO+RL pada simulasi SUMO realistis."""
    data = request.get_json(silent=True) or {}
    use_gui = bool(data.get("gui", False))

    # 1. Kalibrasi lalu lintas dari deteksi YOLO terbaru
    cv_summary = analyze_cctv_and_generate_routes()

    # 2. Jalankan Fixed-Time pada arus YOLO tersebut
    fixed_res = run_realistic_simulation(mode="fixed", use_gui=False, recalibrate=False)

    # 3. Jalankan YOLO + Q-Learning RL pada arus YOLO yang sama (bisa buka SUMO-GUI)
    rl_res = run_realistic_simulation(mode="rl", use_gui=use_gui, recalibrate=False)

    improvement = 0.0
    if fixed_res["avg_waiting_time_sec"] > 0:
        improvement = round(
            ((fixed_res["avg_waiting_time_sec"] - rl_res["avg_waiting_time_sec"])
             / fixed_res["avg_waiting_time_sec"]) * 100,
            1,
        )

    return jsonify({
        "status": "ok",
        "calibration": cv_summary,
        "fixed": fixed_res,
        "rl": rl_res,
        "waiting_time_reduction_pct": improvement,
    })

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    print(f"Starting SmartFlow AI Dashboard at http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)