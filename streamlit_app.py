import json
import os
import random

import cv2
import streamlit as st
import sumolib
from ultralytics import YOLO

from yolo_to_sumo_generator import (
    CLASS_NAMES,
    MODEL_PATH,
    REALISTIC_DIR,
    ROUTE_OUTPUT,
    STATIC_FEEDS_DIR,
    SUMMARY_OUTPUT,
    find_network_file,
    inspect_network_edges,
)

DRONE_DIR = r"datasets/dataset-2/Drone"
INTERSECTION_DIR = r"datasets/Intersection-Flow-5K/images/test"
DRONE_SUBFOLDERS = ["0", "1000", "2000", "3000", "3100", "3200", "3300"]
DIRECTIONS = ["North", "South", "East", "West"]
VALID_EXT = (".jpg", ".jpeg", ".png")
CLASS_IDS = list(CLASS_NAMES.keys())

st.set_page_config(page_title="SmartFlow AI — YOLO Tuner", layout="wide")


@st.cache_resource
def load_model(weights_path: str) -> YOLO:
    return YOLO(weights_path)


def list_images_in_folder(folder_path: str) -> list[str]:
    """Non-recursive listing so rgbMasks subfolders and non-image files are ignored."""
    if not os.path.isdir(folder_path):
        return []
    return [
        os.path.join(folder_path, name)
        for name in os.listdir(folder_path)
        if name.lower().endswith(VALID_EXT)
        and os.path.isfile(os.path.join(folder_path, name))
    ]


def sample_four_images(
    dataset_source: str,
    drone_folders: list[str],
    seed: int | None,
) -> list[str]:
    rng = random.Random(seed)
    if dataset_source == "dataset-2/Drone":
        picked = []
        for folder in drone_folders:
            candidates = list_images_in_folder(os.path.join(DRONE_DIR, folder))
            if not candidates:
                raise FileNotFoundError(f"No images found in {os.path.join(DRONE_DIR, folder)}")
            picked.append(rng.choice(candidates))
        return picked

    candidates = list_images_in_folder(INTERSECTION_DIR)
    if len(candidates) < 4:
        raise FileNotFoundError(f"Expected at least 4 images in {INTERSECTION_DIR}")
    return rng.sample(candidates, 4)


def run_detection(model: YOLO, image_paths: list[str], imgsz: int, conf: float):
    class_totals = {name: 0 for name in CLASS_NAMES.values()}
    direction_stats = {}
    annotated_bgr = {}
    conf_scores = {}

    for direction, img_path in zip(DIRECTIONS, image_paths):
        res = model.predict(
            source=img_path,
            imgsz=imgsz,
            conf=conf,
            classes=CLASS_IDS,
            verbose=False,
        )[0]

        annotated_bgr[direction] = res.plot()
        dir_counts = {name: 0 for name in CLASS_NAMES.values()}
        stop_line_queue = 0
        avg_conf = 0.0

        if res.boxes is not None and len(res.boxes) > 0:
            cls_ids = res.boxes.cls.cpu().numpy().astype(int)
            xywhn = res.boxes.xywhn.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            avg_conf = float(confs.mean())
            for cid, box in zip(cls_ids, xywhn):
                cname = CLASS_NAMES.get(cid, "vehicle")
                dir_counts[cname] += 1
                class_totals[cname] += 1
                if box[1] > 0.55:
                    stop_line_queue += 1

        total_in_frame = sum(dir_counts.values())
        calibrated_vph = max(120, min(950, total_in_frame * 18))
        out_img_name = f"cam_{direction.lower()}.jpg"

        direction_stats[direction] = {
            "source_image": f"{os.path.basename(os.path.dirname(img_path))}/{os.path.basename(img_path)}",
            "feed_url": f"/static/yolo_feeds/{out_img_name}",
            "total_detected": total_in_frame,
            "stop_line_queue": stop_line_queue,
            "calibrated_vph": calibrated_vph,
            "breakdown": dir_counts,
        }
        conf_scores[direction] = avg_conf

    return direction_stats, class_totals, annotated_bgr, conf_scores


def export_to_sumo(
    direction_stats: dict,
    class_totals: dict,
    annotated_bgr: dict,
    seed: int | None = None,
) -> dict:
    """Writes annotated feeds, .sumocfg, .rou.xml, and summary JSON for headless SUMO & Flask."""
    rng = random.Random(seed)
    os.makedirs(STATIC_FEEDS_DIR, exist_ok=True)
    os.makedirs(REALISTIC_DIR, exist_ok=True)

    for direction, img in annotated_bgr.items():
        out_path = os.path.join(STATIC_FEEDS_DIR, f"cam_{direction.lower()}.jpg")
        cv2.imwrite(out_path, img)

    net_path = find_network_file()
    tls_id, incoming_edges, outgoing_edges = inspect_network_edges(net_path)

    total_all = max(1, sum(class_totals.values()))
    probs = {k: max(0.02, v / total_all) for k, v in class_totals.items()}
    norm = sum(probs.values())
    probs = {k: round(v / norm, 4) for k, v in probs.items()}

    simcfg_path = os.path.join(REALISTIC_DIR, "simulation.sumocfg")
    rel_net = os.path.relpath(net_path, REALISTIC_DIR).replace("\\", "/")
    with open(simcfg_path, "w", encoding="utf-8") as f:
        f.write(f"""<?xml version="1.0" encoding="UTF-8"?>
<configuration>
    <input>
        <net-file value="{rel_net}"/>
        <route-files value="calibrated_traffic.rou.xml"/>
    </input>
    <time>
        <begin value="0"/>
        <end value="300"/>
        <step-length value="1.0"/>
    </time>
    <processing>
        <lateral-resolution value="0.8"/>
        <ignore-junction-blocker value="15"/>
        <time-to-teleport value="120"/>
    </processing>
</configuration>
""")

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<routes>",
        '    <!-- 6 Vehicle Classes from YOLO train-3 + Realistic Driver Behavior -->',
        '    <vType id="vehicle_normal" vClass="passenger" length="4.5" width="1.8" accel="2.6" decel="4.5" sigma="0.5" tau="1.1" maxSpeed="13.89" speedFactor="normc(1.0,0.12,0.7,1.3)" color="0.2,0.7,1.0"/>',
        '    <vType id="vehicle_aggressive" vClass="passenger" length="4.5" width="1.8" accel="3.6" decel="5.5" sigma="0.8" tau="0.7" maxSpeed="16.67" speedFactor="normc(1.15,0.1,0.9,1.4)" lcAssertive="1.8" color="1.0,0.3,0.3"/>',
        '    <vType id="bus" vClass="bus" length="11.5" width="2.5" accel="1.3" decel="3.5" sigma="0.4" tau="1.5" maxSpeed="11.11" speedFactor="normc(0.9,0.08,0.7,1.1)" color="1.0,0.75,0.0"/>',
        '    <vType id="truck" vClass="truck" length="9.5" width="2.4" accel="1.4" decel="3.5" sigma="0.4" tau="1.6" maxSpeed="11.11" speedFactor="normc(0.88,0.08,0.7,1.1)" color="0.6,0.4,0.2"/>',
        '    <vType id="engine" vClass="motorcycle" length="2.1" width="0.75" accel="3.8" decel="5.0" sigma="0.7" tau="0.6" maxSpeed="15.28" latAlignment="arbitrary" lcSublane="1.5" color="0.2,1.0,0.5"/>',
        '    <vType id="tricycle" vClass="motorcycle" length="2.8" width="1.3" accel="2.0" decel="4.0" sigma="0.6" tau="1.2" maxSpeed="9.72" latAlignment="right" color="0.8,0.5,1.0"/>',
        '    <vType id="bicycle" vClass="bicycle" length="1.8" width="0.65" accel="1.2" decel="3.0" sigma="0.5" tau="1.0" maxSpeed="5.56" latAlignment="right" color="0.9,0.9,0.9"/>',
    ]

    net = sumolib.net.readNet(net_path)
    flow_idx = 0
    for idx, dir_name in enumerate(DIRECTIONS):
        in_edge_id = incoming_edges[idx % len(incoming_edges)]
        in_edge = net.getEdge(in_edge_id)
        valid_outs = [conn.getID() for conn in in_edge.getOutgoing().keys()] or outgoing_edges
        vph = direction_stats[dir_name]["calibrated_vph"]

        type_weights = [
            ("vehicle_normal", probs["vehicle"] * 0.7),
            ("vehicle_aggressive", probs["vehicle"] * 0.3),
            ("bus", probs["bus"]),
            ("truck", probs["truck"]),
            ("engine", probs["engine"]),
            ("tricycle", probs["tricycle"]),
            ("bicycle", probs["bicycle"]),
        ]

        for vtype, weight in type_weights:
            type_vph = max(10, int(vph * weight))
            out_edge_id = rng.choice(valid_outs)
            route_id = f"route_{flow_idx}"
            lines.append(f'    <route id="{route_id}" edges="{in_edge_id} {out_edge_id}"/>')
            lines.append(
                f'    <flow id="flow_{flow_idx}" type="{vtype}" route="{route_id}" '
                f'begin="0" end="300" vehsPerHour="{type_vph}" departLane="best" departSpeed="max"/>'
            )
            flow_idx += 1

    lines.append("</routes>")
    with open(ROUTE_OUTPUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    summary = {
        "model_used": MODEL_PATH,
        "map50_score": "87.6%",
        "tls_id": tls_id,
        "incoming_edges": incoming_edges,
        "class_totals": class_totals,
        "class_proportions": probs,
        "directions": direction_stats,
    }
    with open(SUMMARY_OUTPUT, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


# --- UI ---
st.title("SmartFlow AI — YOLO Dataset & Threshold Tuner")
st.caption("Model: YOLOv26s (`train-3` • 87.6% mAP50 on 6 vehicle classes, `val-8`) | Sidecar for Flask + headless SUMO")

with st.sidebar:
    st.header("Dataset & Inference")
    dataset_source = st.selectbox(
        "Dataset source",
        ["dataset-2/Drone", "Intersection-Flow-5K (test)"],
    )

    drone_folders = ["0", "1000", "2000", "3000"]
    if dataset_source == "dataset-2/Drone":
        st.subheader("Drone folder per camera")
        drone_folders = [
            st.selectbox(
                f"{direction} folder",
                DRONE_SUBFOLDERS,
                index=idx,
                key=f"folder_{direction}",
            )
            for idx, direction in enumerate(DIRECTIONS)
        ]

    conf = st.slider("Confidence threshold (`conf`)", 0.05, 0.90, 0.38, 0.01)
    imgsz = st.selectbox("Image size (`imgsz`)", [640, 800, 1024, 1280], index=2)

    use_seed = st.checkbox("Lock random seed", value=False)
    seed_val = (
        int(st.number_input("Seed", min_value=0, value=42, step=1))
        if use_seed
        else None
    )

    resample_clicked = st.button("Sample 4 New Frames")

config_key = (dataset_source, tuple(drone_folders))
if (
    "sampled_paths" not in st.session_state
    or st.session_state.get("config_key") != config_key
    or resample_clicked
):
    try:
        st.session_state["sampled_paths"] = sample_four_images(
            dataset_source, drone_folders, seed_val
        )
        st.session_state["config_key"] = config_key
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()

model = load_model(MODEL_PATH)
direction_stats, class_totals, annotated_bgr, conf_scores = run_detection(
    model, st.session_state["sampled_paths"], imgsz, conf
)

total_vehicles = sum(class_totals.values())
avg_vph = round(
    sum(info["calibrated_vph"] for info in direction_stats.values()) / 4
)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Total Detected (4 Feeds)", f"{total_vehicles}")
m2.metric("Avg Calibrated Flow", f"{avg_vph} veh/h")
m3.metric("Confidence (`conf`)", f"{conf:.2f}")
m4.metric("Image Size (`imgsz`)", f"{imgsz}")

st.subheader("Annotated Camera Feeds")
cols = st.columns(4)
for col, direction in zip(cols, DIRECTIONS):
    info = direction_stats[direction]
    rgb_frame = cv2.cvtColor(annotated_bgr[direction], cv2.COLOR_BGR2RGB)
    with col:
        st.image(rgb_frame, caption=f"{direction} — {info['source_image']}")
        st.markdown(
            f"**{info['total_detected']}** detected | "
            f"Avg conf: `{conf_scores[direction]:.2f}` | "
            f"Flow: `{info['calibrated_vph']} veh/h`"
        )
        active_counts = {k: v for k, v in info["breakdown"].items() if v > 0}
        st.caption(
            ", ".join(f"{k}: {v}" for k, v in active_counts.items())
            if active_counts
            else "No detections at current threshold."
        )

st.subheader("Class Totals Across All 4 Cameras")
st.bar_chart(class_totals)

if st.button("Save Feeds & Export SUMO Routes (`calibrated_traffic.rou.xml`)"):
    summary = export_to_sumo(direction_stats, class_totals, annotated_bgr, seed_val)
    st.success(
        f"Saved 4 annotated feeds to `{STATIC_FEEDS_DIR}/`, routes to `{ROUTE_OUTPUT}`, "
        f"and summary to `{SUMMARY_OUTPUT}`."
    )
    with st.expander("Exported Calibration Summary JSON"):
        st.json(summary)

if os.path.isfile("last_realistic_run.json"):
    with st.expander("Latest Saved Headless SUMO Benchmark (`last_realistic_run.json`)"):
        with open("last_realistic_run.json", encoding="utf-8") as f:
            st.json(json.load(f))
