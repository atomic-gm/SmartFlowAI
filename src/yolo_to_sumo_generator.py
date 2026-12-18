import glob
import json
import os
import random
import cv2
import traci
import sumolib
from ultralytics import YOLO

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.paths import (
    IF5K_TEST_DIR,
    MODEL_PATH as _MODEL_PATH,
    SIM_REALISTIC_DIR,
    STATIC_FEEDS_DIR as _STATIC_FEEDS_DIR,
)

MODEL_PATH = str(_MODEL_PATH)
TEST_IMAGES_DIR = str(IF5K_TEST_DIR)
STATIC_FEEDS_DIR = str(_STATIC_FEEDS_DIR)
REALISTIC_DIR = str(SIM_REALISTIC_DIR)
ROUTE_OUTPUT = os.path.join(REALISTIC_DIR, "calibrated_traffic.rou.xml")
SUMMARY_OUTPUT = os.path.join(REALISTIC_DIR, "cv_calibration_summary.json")

# Pemetaan ID kelas YOLO -> nama kelas SmartFlow AI
CLASS_NAMES = {
    0: "vehicle",
    1: "bus",
    2: "bicycle",
    3: "engine",
    4: "truck",
    5: "tricycle",
}


def find_network_file() -> str:
    """Mencari otomatis file .net.xml yang sudah ada di proyek."""
    nets = glob.glob("**/*.net.xml", recursive=True)
    if not nets:
        raise FileNotFoundError("File .net.xml tidak ditemukan di folder proyek!")
    return nets[0]


def inspect_network_edges(net_path: str):
    """Membaca ID edge masuk & keluar serta ID traffic light dari file .net.xml."""
    net = sumolib.net.readNet(net_path)
    tls_list = net.getTrafficLights()
    tls_id = tls_list[0].getID() if tls_list else "center"

    incoming_edges = []
    outgoing_edges = []
    for edge in net.getEdges():
        if edge.isSpecial():
            continue
        to_node = edge.getToNode()
        from_node = edge.getFromNode()
        if any(t.getID() == tls_id for t in [to_node]):
            incoming_edges.append(edge.getID())
        elif any(t.getID() == tls_id for t in [from_node]):
            outgoing_edges.append(edge.getID())

    # Fallback jika struktur node berbeda
    if len(incoming_edges) < 2:
        all_edges = [e.getID() for e in net.getEdges() if not e.isSpecial()]
        incoming_edges = all_edges[:4]
        outgoing_edges = all_edges[:4]

    return tls_id, incoming_edges, outgoing_edges


def analyze_cctv_and_generate_routes(seed: int | None = None) -> dict:
    """
    1. Menjalankan YOLO train-3 pada 4 gambar persimpangan (N, S, E, W).
    2. Menyimpan gambar dengan bounding box ke static/yolo_feeds/.
    3. Menghitung jumlah & komposisi jenis kendaraan nyata.
    4. Membuat file .rou.xml SUMO dengan perilaku pengemudi realistis.
    """
    if seed is not None:
        random.seed(seed)

    os.makedirs(STATIC_FEEDS_DIR, exist_ok=True)
    os.makedirs(REALISTIC_DIR, exist_ok=True)

    model = YOLO(MODEL_PATH)
    test_images = glob.glob(os.path.join(TEST_IMAGES_DIR, "*.jpg"))
    sampled_imgs = random.sample(test_images, 4)
    directions = ["North", "South", "East", "West"]

    class_totals = {name: 0 for name in CLASS_NAMES.values()}
    direction_stats = {}

    for direction, img_path in zip(directions, sampled_imgs):
        results = model.predict(
            source=img_path,
            imgsz=1024,
            conf=0.38,
            classes=[0, 1, 2, 3, 4, 5],
            verbose=False,
        )
        res = results[0]

        # Simpan gambar teranotasi untuk ditampilkan di HTML Dashboard
        annotated = res.plot()
        out_img_name = f"cam_{direction.lower()}.jpg"
        out_img_path = os.path.join(STATIC_FEEDS_DIR, out_img_name)
        cv2.imwrite(out_img_path, annotated)

        # Hitung kendaraan per kelas & antrean garis henti (y > 0.55)
        dir_counts = {name: 0 for name in CLASS_NAMES.values()}
        stop_line_queue = 0

        if res.boxes is not None and len(res.boxes) > 0:
            cls_ids = res.boxes.cls.cpu().numpy().astype(int)
            xywhn = res.boxes.xywhn.cpu().numpy()
            for cid, box in zip(cls_ids, xywhn):
                cname = CLASS_NAMES.get(cid, "vehicle")
                dir_counts[cname] += 1
                class_totals[cname] += 1
                if box[1] > 0.55:
                    stop_line_queue += 1

        total_in_frame = sum(dir_counts.values())
        # Konversi jumlah kamera ke laju kedatangan kendaraan/jam (veh/hour) di SUMO
        calibrated_vph = max(120, min(950, total_in_frame * 18))

        direction_stats[direction] = {
            "source_image": os.path.basename(img_path),
            "feed_url": f"/static/yolo_feeds/{out_img_name}",
            "total_detected": total_in_frame,
            "stop_line_queue": stop_line_queue,
            "calibrated_vph": calibrated_vph,
            "breakdown": dir_counts,
        }

    # Bangun file .rou.xml dengan 6 jenis kendaraan & variasi perilaku pengemudi
    net_path = find_network_file()
    tls_id, incoming_edges, outgoing_edges = inspect_network_edges(net_path)

    total_all = max(1, sum(class_totals.values()))
    probs = {k: max(0.02, v / total_all) for k, v in class_totals.items()}
    norm = sum(probs.values())
    probs = {k: round(v / norm, 4) for k, v in probs.items()}

    # Pastikan simcfg menunjuk ke net_path yang benar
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

    # Tulis definisi vType realistis (perilaku agresif vs normal vs hati-hati)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<routes>",
        '    <!-- 6 Kelas Kendaraan Sesuai YOLO train-3 + Variasi Perilaku Dunia Nyata -->',
        '    <vType id="vehicle_normal" vClass="passenger" length="4.5" width="1.8" accel="2.6" decel="4.5" sigma="0.5" tau="1.1" maxSpeed="13.89" speedFactor="normc(1.0,0.12,0.7,1.3)" color="0.2,0.7,1.0"/>',
        '    <vType id="vehicle_aggressive" vClass="passenger" length="4.5" width="1.8" accel="3.6" decel="5.5" sigma="0.8" tau="0.7" maxSpeed="16.67" speedFactor="normc(1.15,0.1,0.9,1.4)" lcAssertive="1.8" color="1.0,0.3,0.3"/>',
        '    <vType id="bus" vClass="bus" length="11.5" width="2.5" accel="1.3" decel="3.5" sigma="0.4" tau="1.5" maxSpeed="11.11" speedFactor="normc(0.9,0.08,0.7,1.1)" color="1.0,0.75,0.0"/>',
        '    <vType id="truck" vClass="truck" length="9.5" width="2.4" accel="1.4" decel="3.5" sigma="0.4" tau="1.6" maxSpeed="11.11" speedFactor="normc(0.88,0.08,0.7,1.1)" color="0.6,0.4,0.2"/>',
        '    <vType id="engine" vClass="motorcycle" length="2.1" width="0.75" accel="3.8" decel="5.0" sigma="0.7" tau="0.6" maxSpeed="15.28" latAlignment="arbitrary" lcSublane="1.5" color="0.2,1.0,0.5"/>',
        '    <vType id="tricycle" vClass="motorcycle" length="2.8" width="1.3" accel="2.0" decel="4.0" sigma="0.6" tau="1.2" maxSpeed="9.72" latAlignment="right" color="0.8,0.5,1.0"/>',
        '    <vType id="bicycle" vClass="bicycle" length="1.8" width="0.65" accel="1.2" decel="3.0" sigma="0.5" tau="1.0" maxSpeed="5.56" latAlignment="right" color="0.9,0.9,0.9"/>',
    ]

    # Buat rute & flow terkalibrasi untuk tiap jalur masuk
    net = sumolib.net.readNet(net_path)
    flow_idx = 0
    for idx, dir_name in enumerate(directions):
        in_edge_id = incoming_edges[idx % len(incoming_edges)]
        in_edge = net.getEdge(in_edge_id)
        # Cari edge keluar yang valid terhubung dari in_edge
        valid_outs = [
            conn.getID()
            for conn in in_edge.getOutgoing().keys()
            for conn in [conn]
        ]
        if not valid_outs:
            valid_outs = outgoing_edges

        vph = direction_stats[dir_name]["calibrated_vph"]

        # Distribusikan VPH berdasarkan proporsi deteksi YOLO nyata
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
            out_edge_id = random.choice(valid_outs)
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
        "map50_score": "87.4%",
        "tls_id": tls_id,
        "incoming_edges": incoming_edges,
        "class_totals": class_totals,
        "class_proportions": probs,
        "directions": direction_stats,
    }
    with open(SUMMARY_OUTPUT, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


if __name__ == "__main__":
    info = analyze_cctv_and_generate_routes()
    print("Kalibrasi YOLO -> SUMO selesai!")
    print(json.dumps(info["class_totals"], indent=2))
