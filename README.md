# SmartFlow AI

Adaptive traffic light control system powered by a fine-tuned **YOLO26s** 6-class vehicle detector, **SUMO** (Simulation of Urban MObility) traffic simulation, and **tabular Q-Learning**, with a **Flask** web dashboard.

- **Course / Assessment:** COMP6065001 — Artificial Intelligence (AOL Final Presentation, 2026–2027 / Semester 3, School of Computer Science, BINUS University)[cite: 7]
- **Focus Area:** SDG #11 — Sustainable Cities and Communities (*Traffic congestion in major cities*)[cite: 7]

## Key Features

- **6-Class Traffic Detection (YOLO26s @ 1024px):** Detects `vehicle`, `bus`, `bicycle`, `engine`, `truck`, and `tricycle` across intersection-level and aerial drone perspectives (~54–58 FPS on RTX 4050 Laptop GPU).
- **CV-to-SUMO Calibration Pipeline:** Converts multi-camera YOLO detections (`cam_north`, `cam_east`, `cam_south`, `cam_west`) into calibrated SUMO route files (`simulations/realistic/calibrated_traffic.rou.xml`) and annotated camera feeds (`app/static/yolo_feeds/`).
- **Reinforcement Learning Control:** Compares Fixed-Time signal control (30s/30s) against a tabular Q-Learning agent in both classic (`simulations/classic/`) and CV-calibrated 300-second realistic (`simulations/realistic/`) SUMO simulations.
- **Flask Web Dashboard (`app/app.py`):** Displays annotated camera feeds, training/simulation controls, Q-table decision logs, and benchmark results.

## Class Mapping (Final Model)

Final checkpoint: `models/best.pt` (9,467,502 parameters, 120 fused layers, 20.8 GFLOPs).

| ID | Class Name | Description |
| :---: | :--- | :--- |
| `0` | `vehicle` | Cars, vans (in IF5K), and general passenger vehicles |
| `1` | `bus` | Buses and public transit vehicles |
| `2` | `bicycle` | Bicycles / two-wheelers without engine class |
| `3` | `engine` | Motorized / engine-class vehicles (oversampled 3x in training) |
| `4` | `truck` | Trucks (includes `van`/`lorry` merged in drone annotations) |
| `5` | `tricycle` | Tricycles / three-wheeled vehicles |

## Model Iterations & Evaluation Results

All experiments below used **YOLO26s** (with `train-3`, `train-4`, and `train-6-6cls-1024` trained at `imgsz=1024`, and `train-5-6cls` at `imgsz=640`).

### Experiment Summary

| Run | Classes | `imgsz` | IF5K `val` mAP50 | IF5K `test` mAP50 | Drone `val` mAP50 | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `train-3` | 8 | 1024 | 87.6% *(6 veh. cls)* | — | 40.7% *(136 imgs, 2 cls)* | Baseline IF5K model |
| `train-4` | 8 | 1024 | 87.5% *(6 veh. cls)* | — | 91.8% *(136 imgs, 2 cls)* | Added Drone data |
| `train-5-6cls` | 6 | 640 | 81.1% *(85.5% @1024)* | 80.8% | 94.2% *(254 imgs, 4 cls)* | Removed `obstacle`/`pedestrian`; recall dropped due to 640px |
| **`train-6-6cls-1024`** | **6** | **1024** | **88.0%** | **87.6%** | **96.7%** *(254 imgs, 4 cls)* | **Final model** (fine-tuned from `train-4`, `engine` oversampled 3x) |

### Final Model (`train-6-6cls-1024`) — Detailed Metrics @ 1024px

**IF5K `test` (723 images, 28,547 instances)** — `18.4 ms/image (~54.3 FPS)` *(3.5 ms pre / 14.0 ms inf / 0.9 ms post)*

| Class | Precision | Recall | mAP50 | mAP50-95 |
| :--- | :---: | :---: | :---: | :---: |
| **`all`** | **90.3%** | **81.7%** | **87.6%** | **68.5%** |
| `vehicle` | 95.3% | 88.6% | 93.7% | 75.9% |
| `bus` | 94.4% | 87.6% | 90.9% | 77.6% |
| `bicycle` | 91.8% | 79.6% | 88.1% | 57.5% |
| `engine` *(80 inst.)* | 77.3% | 76.7% | 81.8% | 62.8% |
| `truck` | 89.8% | 76.2% | 83.6% | 65.1% |
| `tricycle` | 93.5% | 81.5% | 87.3% | 71.8% |

**IF5K `val` (722 images, 27,716 instances)** — `17.2 ms/image (~58.1 FPS)` *(2.7 ms pre / 13.9 ms inf / 0.6 ms post)*

| Class | Precision | Recall | mAP50 | mAP50-95 |
| :--- | :---: | :---: | :---: | :---: |
| **`all`** | **90.7%** | **82.4%** | **88.0%** | **70.2%** |
| `vehicle` | 94.8% | 89.6% | 93.7% | 76.4% |
| `bus` | 93.6% | 85.7% | 90.2% | 76.4% |
| `bicycle` | 89.5% | 80.4% | 87.9% | 57.9% |
| `engine` *(74 inst.)* | 85.4% | 78.4% | 84.7% | 71.6% |
| `truck` | 88.5% | 76.2% | 82.7% | 64.2% |
| `tricycle` | 92.5% | 84.0% | 88.8% | 74.6% |

**Drone `val` (254 images, 3,780 instances, 4 present classes)** — `17.4 ms/image (~57.5 FPS)` *(2.1 ms pre / 14.7 ms inf / 0.6 ms post)*

| Class | Precision | Recall | mAP50 | mAP50-95 |
| :--- | :---: | :---: | :---: | :---: |
| **`all`** | **92.6%** | **96.3%** | **96.7%** | **83.0%** |
| `vehicle` | 95.0% | 98.7% | 95.6% | 87.4% |
| `bus` | 97.6% | 97.5% | 98.9% | 95.6% |
| `bicycle` | 97.1% | 90.2% | 96.8% | 66.5% |
| `truck` | 80.8% | 98.8% | 95.5% | 82.3% |

### Training Configuration (`train-6-6cls-1024`)

- **Base weights:** `train-4` (`best.pt`)
- **Resolution & batch:** `imgsz=1024`, `batch=4`
- **Schedule:** `40` epochs (`4.74 hours` on NVIDIA GeForce RTX 4050 Laptop GPU, 6 GB VRAM)
- **Optimizer:** `AdamW`, `lr0=0.0005`, `lrf=0.01`, `cos_lr=True`, `warmup_epochs=3.0`
- **Loss & augmentation:** `close_mosaic=12`, `box=8.5`, `amp=True`
- **Software stack:** Python `3.13.15`, PyTorch `2.11.0+cu128`, Ultralytics `8.4.239`

### Evaluation Visuals

![Training curves](docs/eval/training/results.png)

| IF5K `test` Normalized Confusion Matrix | Drone `val` Normalized Confusion Matrix |
| :---: | :---: |
| ![IF5K test confusion matrix](docs/eval/if5k_test/confusion_matrix_normalized.png) | ![Drone val confusion matrix](docs/eval/drone_val/confusion_matrix_normalized.png) |

| Camera North | Camera East | Camera South | Camera West |
| :---: | :---: | :---: | :---: |
| ![North](app/static/yolo_feeds/cam_north.jpg) | ![East](app/static/yolo_feeds/cam_east.jpg) | ![South](app/static/yolo_feeds/cam_south.jpg) | ![West](app/static/yolo_feeds/cam_west.jpg) |

## Dataset Summary & Limitations

Raw datasets are excluded from this repository via `.gitignore`.

- **Intersection-Flow-5K (`IF5K`):** `5,483` train / `722` val / `723` test (`6,928` images total).
- **Drone (`dataset-2/Drone` via `drone-mscoco.json`):** Sampled at `STEP = 3` (`254` val images; `~842` train images in `train-5/6`, `~980` in `train-4`).
- **Unique images across all stages:** `~6,463` train / `~8,162` including val & test (with `engine` images repeated 3× inside `train_balanced.txt`).

**Known Limitations:**
- **`van` vs `truck` label mapping on Drone data:** The `lorry` category in `drone-mscoco.json` merges vans with trucks, resulting in lower `truck` precision (`80.8%`) compared to recall (`98.8%`) on `Drone val`.
- **Drone validation split:** `Drone val` is sampled from sequence tails (`0`, `1000`, `2000` with a 20-frame gap, plus `3000–3300`). Additionally, 118 tail frames are directly adjacent (1 frame apart) to frames seen during `train-4`, so the `96.7%` mAP50 reflects performance under similar viewpoints and altitudes rather than completely unseen locations.
- **Rare `engine` class:** `IF5K val` and `test` contain only `74` and `80` `engine` instances respectively, making per-class metrics sensitive to individual detections.

## Repository Structure

```text
SmartFlowAI/
├── app/
│   ├── app.py                          # Flask web dashboard server
│   ├── html/
│   │   └── index.html                  # Dashboard HTML template
│   └── static/
│       ├── css/dashboard.css           # Light neutral stylesheet
│       ├── js/dashboard.js             # Chart.js & API logic
│       └── yolo_feeds/                 # Annotated approach camera feeds
├── docs/                               # Evaluation plots & documentation
├── models/
│   ├── best.pt                         # Final YOLO26s checkpoint (6 classes)
│   ├── q_table.pkl                     # Classic tabular Q-table
│   └── q_table_realistic.pkl           # Sublane Q-table
├── outputs/
│   ├── results.json
│   └── training_status.json
├── scripts/
│   ├── prepare_smartflow_6cls.py       # Dataset builder (6-class + engine oversampling)
│   └── run_demo.py                     # SUMO GUI demo launcher
├── simulations/
│   ├── classic/                        # Classic SUMO intersection & config files
│   └── realistic/                      # CV-calibrated SUMO scenario & run summary
├── src/
│   ├── paths.py                        # Centralized path definitions
│   ├── q_learning_agent.py             # Q-Learning agent implementation
│   ├── realistic_cv_sumo_runner.py     # 300s realistic CV-calibrated SUMO benchmark
│   ├── train_and_compare.py            # Tabular Q-Learning training & comparison
│   └── yolo_to_sumo_generator.py       # YOLO inference -> SUMO route & camera feeds
├── README.md
└── requirements.txt
```

## Getting Started

### 1. Prerequisites

- **Python 3.10+** (developed & tested on Python `3.13.15`)
- **Eclipse SUMO** installed on your system with the `SUMO_HOME` environment variable configured (required for simulation scripts)
- *(Optional)* NVIDIA GPU with CUDA support for faster YOLO inference

### 2. Installation

```bash
git clone [https://github.com/atomic-gm/SmartFlowAI.git](https://github.com/atomic-gm/SmartFlowAI.git)
cd SmartFlowAI

python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. External Datasets (Optional)

The Flask dashboard includes pre-generated feeds (`app/static/yolo_feeds/`) and SUMO configs (`simulations/realistic/`), so you can inspect the dashboard without downloading datasets. To re-run dataset preparation or YOLO evaluation, place the datasets under:

```text
datasets/
├── Intersection-Flow-5K/
└── dataset-2/Drone/
```

And rebuild the 6-class dataset with:

```bash
python scripts/prepare_smartflow_6cls.py
```

### 4. Step-by-Step Operating Guide

Run all commands from the repository root (`SmartFlowAI/`) with `.venv` activated:

1. **Start the Flask dashboard:**
   ```bash
   python app/app.py
   ```
   Open `http://127.0.0.1:7860` in your browser.
2. **Train or evaluate tabular Q-Learning (700s classic benchmark):**
   - Click **Train Q-learning (15 episodes)** to run headless SUMO training and update the convergence chart, KPI cards, and trajectory plots.
   - Once **Model ready** appears, click **Run Q-learning GUI** or **Run fixed-time GUI (30s/30s)** to inspect either controller in SUMO GUI.
   - Use **Reset model** to clear `models/q_table.pkl` and return to an untrained state.
3. **Run YOLO26s calibration & 300s sublane benchmark:**
   - Scroll to **Camera Calibration & Sublane Simulation**.
   - Click **Run calibration & benchmark** to detect vehicles across the four approach frames, export `simulations/realistic/calibrated_traffic.rou.xml`, and compare Fixed-Time vs. YOLO26s + Q-learning.
   - Click **Open in SUMO GUI** to watch the calibrated sublane simulation live.
4. **Stop the server:** Press `Ctrl+C` in the terminal when finished.

### 5. CLI Commands

```bash
# Launch the Flask web dashboard
python app/app.py

# Regenerate annotated feeds and calibrated SUMO traffic routes
python src/yolo_to_sumo_generator.py

# Run the realistic CV-calibrated SUMO benchmark (300s)
python src/realistic_cv_sumo_runner.py

# Train and compare tabular Q-Learning vs Fixed-Time control
python src/train_and_compare.py --no-gui

# Launch the SUMO demo ('rl' or 'fixed')
python scripts/run_demo.py rl
```

### 6. Reproducing Validation (with datasets present)

```bash
yolo detect val model=models/best.pt data=datasets/smartflow_6cls/if5k_6cls.yaml imgsz=1024 split=test name=test_if5k_6cls_t6
yolo detect val model=models/best.pt data=datasets/smartflow_6cls/drone_6cls.yaml imgsz=1024 name=val_drone_6cls_t6
```
