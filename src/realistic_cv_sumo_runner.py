import json
import os
import pickle
import random
import sys
import traci
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.paths import (
    Q_TABLE_PATH as _Q_TABLE_PATH,
    REALISTIC_Q_TABLE_PATH as _REALISTIC_Q_TABLE_PATH,
    REALISTIC_RESULTS_PATH,
    REALISTIC_SUMOCFG,
    REALISTIC_SUMMARY_PATH,
)

from src.yolo_to_sumo_generator import analyze_cctv_and_generate_routes

SIMCFG_PATH = str(REALISTIC_SUMOCFG)
Q_TABLE_PATH = str(_Q_TABLE_PATH)
REALISTIC_Q_TABLE_PATH = str(_REALISTIC_Q_TABLE_PATH)
RESULTS_PATH = str(REALISTIC_RESULTS_PATH)
SUMMARY_PATH = str(REALISTIC_SUMMARY_PATH)



def bucket_count(count: int) -> int:
    if count <= 2:
        return 0
    elif count <= 6:
        return 1
    return 2


def choose_adaptive_action(q_table, state, green_queue, red_queue, green_elapsed):
    """
    Memilih aksi (0 = KEEP, 1 = SWITCH) dari Q-Table yang sudah di-fine-tune.
    Jika state belum pernah dikunjungi, gunakan perbandingan antrean aktual
    agar lampu hijau tidak terkunci di satu arah.
    """
    raw_q = q_table.get(state)
    if raw_q is None:
        raw_q = q_table.get(str(state))

    if raw_q is not None and abs(float(raw_q[0]) - float(raw_q[1])) > 1e-4:
        q_keep, q_switch = float(raw_q[0]), float(raw_q[1])
        # Cegah satu arah menunggu terlalu lama (> 40 detik)
        if green_elapsed >= 40 and red_queue > 0:
            return 1, q_keep, q_switch
        # Cegah perpindahan terlalu cepat (< 10 detik) jika jalur hijau masih ramai
        if green_elapsed < 10 and green_queue > red_queue:
            return 0, q_keep, q_switch
        return (1 if q_switch > q_keep else 0), q_keep, q_switch

    # Fallback jika state belum ada di Q-Table
    if green_elapsed >= 30 and red_queue > 0:
        action = 1
    elif red_queue > green_queue + 1:
        action = 1
    else:
        action = 0

    q_keep_est = round(-float(green_queue) * 1.5, 2)
    q_switch_est = round(-float(red_queue) * 1.5, 2)
    return action, q_keep_est, q_switch_est


def finetune_on_realistic(tls_id, edges, ns_phase_idx, ew_phase_idx, base_q_table, episodes=10):
    """
    Melatih ulang (fine-tuning) Q-Table secara cepat pada arus realistis
    hasil kalibrasi YOLO (sublane 0.8m) agar mengenali pola kepadatan padat.
    """
    q_table = {k: [float(v[0]), float(v[1])] for k, v in base_q_table.items()}
    alpha = 0.25
    gamma = 0.9
    epsilon = 0.35

    sumo_cmd = [
        "sumo",
        "-c", SIMCFG_PATH,
        "--lateral-resolution", "0.8",
        "--no-step-log", "true",
        "--quit-on-end",
    ]

    for _ in range(episodes):
        traci.start(sumo_cmd)
        current_phase = 0
        green_elapsed = 0
        traci.trafficlight.setPhase(tls_id, ns_phase_idx)

        counts = [traci.edge.getLastStepHaltingNumber(e) for e in edges]
        state = (
            bucket_count(counts[0]),
            bucket_count(counts[1]),
            bucket_count(counts[2]),
            bucket_count(counts[3]),
            current_phase,
        )

        for step in range(10, 300, 10):
            if state not in q_table:
                q_table[state] = [0.0, 0.0]

            green_q = (counts[0] + counts[1]) if current_phase == 0 else (counts[2] + counts[3])
            red_q = (counts[2] + counts[3]) if current_phase == 0 else (counts[0] + counts[1])

            if green_elapsed >= 40 and red_q > 0:
                action = 1
            elif random.random() < epsilon:
                action = random.choice([0, 1])
            else:
                action = 1 if q_table[state][1] > q_table[state][0] else 0

            if action == 1:
                current_phase = 1 - current_phase
                green_elapsed = 0
                traci.trafficlight.setPhase(tls_id, ns_phase_idx if current_phase == 0 else ew_phase_idx)

            halting_sum = 0
            wait_sum = 0.0
            for _ in range(10):
                traci.simulationStep()
                green_elapsed += 1
                for e in edges:
                    halting_sum += traci.edge.getLastStepHaltingNumber(e)
                    wait_sum += traci.edge.getWaitingTime(e)

            reward = -(halting_sum + 0.25 * wait_sum)
            counts = [traci.edge.getLastStepHaltingNumber(e) for e in edges]
            next_state = (
                bucket_count(counts[0]),
                bucket_count(counts[1]),
                bucket_count(counts[2]),
                bucket_count(counts[3]),
                current_phase,
            )
            if next_state not in q_table:
                q_table[next_state] = [0.0, 0.0]

            best_next = max(q_table[next_state])
            q_table[state][action] += alpha * (reward + gamma * best_next - q_table[state][action])
            state = next_state

        traci.close()
        epsilon = max(0.05, epsilon * 0.8)

    os.makedirs(os.path.dirname(REALISTIC_Q_TABLE_PATH), exist_ok=True)
    with open(REALISTIC_Q_TABLE_PATH, "wb") as f:
        pickle.dump(q_table, f)

    return q_table


def run_realistic_simulation(mode: str = "rl", use_gui: bool = False, recalibrate: bool = True, step_delay_ms: int = 250) -> dict:
    
    """
    Menjalankan simulasi SUMO realistis yang dikalibrasi oleh YOLO train-3.
    mode: 'rl' (YOLO + Q-Learning) atau 'fixed' (Lampu Konvensional Tetap)
    """
    if os.name != "nt" and not os.environ.get("DISPLAY"):
        use_gui = False

    if recalibrate or not os.path.exists(SUMMARY_PATH):
        cv_summary = analyze_cctv_and_generate_routes()
    else:
        with open(SUMMARY_PATH, "r", encoding="utf-8") as f:
            cv_summary = json.load(f)
            
    tls_id = cv_summary["tls_id"]
    edges = list(cv_summary["incoming_edges"])
    while len(edges) < 4:
        edges.append(edges[0])
    edges = edges[:4]

    # Deteksi indeks fase NS & EW sebelum menjalankan simulasi utama
    probe_cmd = ["sumo", "-c", SIMCFG_PATH, "--no-step-log", "true", "--quit-on-end"]
    traci.start(probe_cmd)
    num_phases = len(traci.trafficlight.getAllProgramLogics(tls_id)[0].phases)
    traci.close()

    ns_phase_idx = 0
    ew_phase_idx = 2 if num_phases >= 4 else (1 if num_phases >= 2 else 0)

    # Muat & fine-tune Q-Table untuk skenario realistis
    q_table = {}
    if mode == "rl":
        base_q = {}
        if os.path.exists(Q_TABLE_PATH):
            with open(Q_TABLE_PATH, "rb") as f:
                base_q = pickle.load(f)

        if recalibrate or not os.path.exists(REALISTIC_Q_TABLE_PATH):
            q_table = finetune_on_realistic(
                tls_id=tls_id,
                edges=edges,
                ns_phase_idx=ns_phase_idx,
                ew_phase_idx=ew_phase_idx,
                base_q_table=base_q,
                episodes=10,
            )
        else:
            with open(REALISTIC_Q_TABLE_PATH, "rb") as f:
                q_table = pickle.load(f)

    sumo_bin = "sumo-gui" if use_gui else "sumo"
    sumo_cmd = [
        sumo_bin,
        "-c", SIMCFG_PATH,
        "--lateral-resolution", "0.8",
        "--no-step-log", "true",
    ]

    if use_gui:
        sumo_cmd.extend([
            "--delay", str(step_delay_ms),
            "--start",
        ])
    else:
        sumo_cmd.append("--quit-on-end")

    traci.start(sumo_cmd)

    total_waiting_time = 0.0
    total_queue_steps = 0
    max_waiting_time = 0.0
    phase_switches = 0
    decision_logs = []
    timeline = []
    seen_vehicles = {}

    current_phase = 0  # 0 = NS Green, 1 = EW Green
    green_elapsed = 0
    traci.trafficlight.setPhase(tls_id, ns_phase_idx)
    steps = 300

    for step in range(steps):
        traci.simulationStep()
        green_elapsed += 1

        for vid in traci.vehicle.getIDList():
            if vid not in seen_vehicles:
                seen_vehicles[vid] = traci.vehicle.getTypeID(vid)
            v_wait = traci.vehicle.getAccumulatedWaitingTime(vid)
            if v_wait > max_waiting_time:
                max_waiting_time = v_wait

        counts = [traci.edge.getLastStepHaltingNumber(e) for e in edges]
        wait_step = sum(traci.edge.getWaitingTime(e) for e in edges)
        total_waiting_time += wait_step
        total_queue_steps += sum(counts)

        # Evaluasi keputusan lampu setiap 10 detik
        if step > 0 and step % 10 == 0:
            timeline.append({
                "time": step,
                "queue": sum(counts),
                "avg_wait": round(total_waiting_time / max(1, len(seen_vehicles)), 2),
            })

            if mode == "fixed":
                if step % 30 == 0:
                    current_phase = 1 - current_phase
                    green_elapsed = 0
                    phase_switches += 1
                    traci.trafficlight.setPhase(tls_id, ns_phase_idx if current_phase == 0 else ew_phase_idx)
            else:
                state = (
                    bucket_count(counts[0]),
                    bucket_count(counts[1]),
                    bucket_count(counts[2]),
                    bucket_count(counts[3]),
                    current_phase,
                )
                green_q = (counts[0] + counts[1]) if current_phase == 0 else (counts[2] + counts[3])
                red_q = (counts[2] + counts[3]) if current_phase == 0 else (counts[0] + counts[1])

                action, q_keep, q_switch = choose_adaptive_action(
                    q_table, state, green_q, red_q, green_elapsed
                )

                if action == 1:
                    current_phase = 1 - current_phase
                    green_elapsed = 0
                    phase_switches += 1
                    traci.trafficlight.setPhase(tls_id, ns_phase_idx if current_phase == 0 else ew_phase_idx)

                decision_logs.append({
                    "second": step,
                    "counts": counts,
                    "state": list(state),
                    "q_keep": round(q_keep, 2),
                    "q_switch": round(q_switch, 2),
                    "action": "SWITCH" if action == 1 else "KEEP",
                    "active_green": "North-South" if current_phase == 0 else "East-West",
                })

    traci.close()

    sim_vehicle_breakdown = {}
    for vtype in seen_vehicles.values():
        sim_vehicle_breakdown[vtype] = sim_vehicle_breakdown.get(vtype, 0) + 1

    avg_wait = round(total_waiting_time / max(1, len(seen_vehicles)), 2)
    avg_queue = round(total_queue_steps / steps, 2)

    result = {
        "mode": mode,
        "total_simulated_vehicles": len(seen_vehicles),
        "avg_waiting_time_sec": avg_wait,
        "avg_queue_length": avg_queue,
        "max_waiting_time_sec": round(max_waiting_time, 1),
        "phase_switches": phase_switches,
        "simulated_vehicle_types": sim_vehicle_breakdown,
        "timeline": timeline,
        "decision_logs": decision_logs,
        "cv_calibration": cv_summary,
    }

    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    return result


if __name__ == "__main__":
    gui_flag = "--gui" in sys.argv
    mode_arg = "fixed" if "fixed" in sys.argv else "rl"
    out = run_realistic_simulation(mode=mode_arg, use_gui=gui_flag)
    print(json.dumps({
        "mode": out["mode"],
        "total_simulated_vehicles": out["total_simulated_vehicles"],
        "avg_waiting_time_sec": out["avg_waiting_time_sec"],
        "avg_queue_length": out["avg_queue_length"],
        "max_waiting_time_sec": out["max_waiting_time_sec"],
        "simulated_vehicle_types": out["simulated_vehicle_types"],
    }, indent=2))
