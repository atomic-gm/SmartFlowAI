from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

APP_DIR = PROJECT_ROOT / "app"
STATIC_DIR = APP_DIR / "static"
STATIC_FEEDS_DIR = STATIC_DIR / "yolo_feeds"
TEMPLATES_DIR = APP_DIR / "html"

MODELS_DIR = PROJECT_ROOT / "models"
MODEL_PATH = MODELS_DIR / "best.pt"
Q_TABLE_PATH = MODELS_DIR / "q_table.pkl"
REALISTIC_Q_TABLE_PATH = MODELS_DIR / "q_table_realistic.pkl"

DATASETS_DIR = PROJECT_ROOT / "datasets"
DRONE_DIR = DATASETS_DIR / "dataset-2" / "Drone"
IF5K_TEST_DIR = DATASETS_DIR / "Intersection-Flow-5K" / "images" / "test"

SIM_CLASSIC_DIR = PROJECT_ROOT / "simulations" / "classic"
CLASSIC_SUMOCFG = SIM_CLASSIC_DIR / "intersection.sumocfg"

SIM_REALISTIC_DIR = PROJECT_ROOT / "simulations" / "realistic"
REALISTIC_SUMOCFG = SIM_REALISTIC_DIR / "simulation.sumocfg"
REALISTIC_SUMMARY_PATH = SIM_REALISTIC_DIR / "cv_calibration_summary.json"
REALISTIC_RESULTS_PATH = SIM_REALISTIC_DIR / "last_realistic_run.json"

OUTPUTS_DIR = PROJECT_ROOT / "simulations" / "outputs"
RESULTS_PATH = OUTPUTS_DIR / "results.json"
STATUS_PATH = OUTPUTS_DIR / "training_status.json"
