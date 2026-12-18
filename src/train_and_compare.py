import argparse
import json
import random
import time
from pathlib import Path
import traci
import sys
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.paths import CLASSIC_SUMOCFG, Q_TABLE_PATH, RESULTS_PATH, STATUS_PATH
from src.q_learning_agent import QLearningAgent

from src.q_learning_agent import QLearningAgent

SUMO_CFG = str(CLASSIC_SUMOCFG)

INBOUND_EDGES = ["N2C", "S2C", "E2C", "W2C"]
MIN_GREEN = 10
MAX_GREEN = 50
YELLOW_TIME = 3
DECISION_INTERVAL = 5
FIXED_GREEN_TIME = 30
SIM_STEPS = 700


def write_status(status, message, current_ep=0, total_ep=15, partial_history=None, fixed_baseline=None):
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "message": message,
        "current_episode": current_ep,
        "total_episodes": total_ep,
        "partial_history": partial_history or [],
        "fixed_baseline": fixed_baseline,
    }
    STATUS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def reset_artifacts():
    if Q_TABLE_PATH.exists():
        Q_TABLE_PATH.unlink()
    if RESULTS_PATH.exists():
        RESULTS_PATH.unlink()
    write_status("idle", "Model reset to blank slate. Ready to train.")
    print("Reset complete: cleared q_table.pkl and results.json.")


def discretize_queue(count):
    if count <= 2:
        return 0
    elif count <= 6:
        return 1
    return 2


def get_queues():
    return [traci.edge.getLastStepHaltingNumber(edge) for edge in INBOUND_EDGES]


def get_state(current_green):
    return tuple(discretize_queue(q) for q in get_queues()) + (current_green,)


def setup_four_phase_signal():
    links = traci.trafficlight.getControlledLinks("C")
    ns_green, ns_yellow, ew_green, ew_yellow = [], [], [], []

    for link_group in links:
        from_lane = link_group[0][0]
        if from_lane.startswith(("N2C", "S2C")):
            ns_green.append("G")
            ns_yellow.append("y")
            ew_green.append("r")
            ew_yellow.append("r")
        else:
            ns_green.append("r")
            ns_yellow.append("r")
            ew_green.append("G")
            ew_yellow.append("y")

    phases = [
        traci.trafficlight.Phase(999, "".join(ns_green)),
        traci.trafficlight.Phase(999, "".join(ns_yellow)),
        traci.trafficlight.Phase(999, "".join(ew_green)),
        traci.trafficlight.Phase(999, "".join(ew_yellow)),
    ]
    logic = traci.trafficlight.Logic("smartflow_rl", 0, 0, phases)
    traci.trafficlight.setProgramLogic("C", logic)
    traci.trafficlight.setProgram("C", "smartflow_rl")
    traci.trafficlight.setPhase("C", 0)


def run_episode(mode="fixed", agent=None, training=False, gui=False, seed=None):
    binary = "sumo-gui" if gui else "sumo"
    sumo_cmd = [binary, "-c", SUMO_CFG, "--start", "--quit-on-end", "--no-warnings"]
    if seed is not None:
        sumo_cmd.extend(["--seed", str(seed)])
    else:
        sumo_cmd.append("--random")

    traci.start(sumo_cmd)
    setup_four_phase_signal()

    current_green = 0
    phase_timer = 0
    step = 0

    total_queue_steps = 0
    throughput = 0
    max_wait = 0.0
    veh_waits = {}
    timeline = []

    prev_state = None
    prev_action = None
    prev_queue = sum(get_queues())

    def advance_one_second():
        nonlocal step, phase_timer, total_queue_steps, throughput, max_wait
        traci.simulationStep()
        if gui:
            time.sleep(0.04)

        step += 1
        phase_timer += 1
        curr_q = sum(get_queues())
        total_queue_steps += curr_q
        throughput += traci.simulation.getArrivedNumber()

        for veh_id in traci.vehicle.getIDList():
            wait = traci.vehicle.getAccumulatedWaitingTime(veh_id)
            veh_waits[veh_id] = wait
            if wait > max_wait:
                max_wait = wait

        if step % 25 == 0:
            curr_avg_wait = round(sum(veh_waits.values()) / max(len(veh_waits), 1), 2)
            timeline.append(
                {
                    "time": step,
                    "queue": curr_q,
                    "avg_wait": curr_avg_wait,
                }
            )

    try:
        while step < SIM_STEPS:
            if mode == "fixed":
                advance_one_second()
                if phase_timer >= FIXED_GREEN_TIME and step < SIM_STEPS:
                    yellow_phase = 1 if current_green == 0 else 3
                    traci.trafficlight.setPhase("C", yellow_phase)
                    for _ in range(YELLOW_TIME):
                        if step < SIM_STEPS:
                            advance_one_second()
                    current_green = 1 - current_green
                    traci.trafficlight.setPhase("C", 0 if current_green == 0 else 2)
                    phase_timer = 0

            elif mode == "rl":
                if phase_timer >= MIN_GREEN and (phase_timer - MIN_GREEN) % DECISION_INTERVAL == 0:
                    state = get_state(current_green)
                    curr_queue = sum(get_queues())

                    if prev_state is not None and training:
                        reward = (prev_queue - curr_queue) - 0.1 * curr_queue
                        agent.learn(prev_state, prev_action, reward, state)

                    action = agent.choose_action(state)
                    if phase_timer >= MAX_GREEN:
                        action = 1 - current_green

                    prev_state = state
                    prev_action = action
                    prev_queue = curr_queue

                    if action != current_green:
                        yellow_phase = 1 if current_green == 0 else 3
                        traci.trafficlight.setPhase("C", yellow_phase)
                        for _ in range(YELLOW_TIME):
                            if step < SIM_STEPS:
                                advance_one_second()
                        current_green = action
                        traci.trafficlight.setPhase("C", 0 if current_green == 0 else 2)
                        phase_timer = 0

                if step < SIM_STEPS:
                    advance_one_second()
    except traci.exceptions.FatalTraCIError:
        pass
    finally:
        try:
            traci.close()
        except Exception:
            pass

    avg_queue = round(total_queue_steps / SIM_STEPS, 2)
    avg_wait = round(sum(veh_waits.values()) / max(len(veh_waits), 1), 2)
    return {
        "avg_queue": avg_queue,
        "avg_wait": avg_wait,
        "max_wait": round(max_wait, 2),
        "throughput": throughput,
        "timeline": timeline,
    }


def train_pipeline(open_gui_after=True):
    Q_TABLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

    try:
        write_status("running", "Step 1/3: Running Fixed-Time Baseline (30s N/S, 30s E/W)...", 0, 15, [], None)
        print("1. Running Fixed-Time Baseline (30s N/S, 30s E/W)...")
        eval_seed = random.randint(1, 999999)
        fixed_metrics = run_episode(mode="fixed", gui=False, seed=eval_seed)
        fixed_summary = {k: v for k, v in fixed_metrics.items() if k != "timeline"}
        print(
            f"   Fixed-Time -> Avg Queue: {fixed_metrics['avg_queue']} | "
            f"Avg Wait: {fixed_metrics['avg_wait']}s | Throughput: {fixed_metrics['throughput']}\n"
        )

        print("2. Training Q-Learning Agent for 15 episodes...")
        agent = QLearningAgent()
        training_history = []
        for ep in range(1, 16):
            write_status(
                "running",
                f"Step 2/3: Training Q-Learning Episode {ep}/15 (epsilon={agent.epsilon:.2f})...",
                ep,
                15,
                training_history,
                fixed_summary,
            )
            metrics = run_episode(mode="rl", agent=agent, training=True, gui=False)
            agent.decay_epsilon()
            ep_summary = {k: v for k, v in metrics.items() if k != "timeline"}
            training_history.append({"episode": ep, **ep_summary})
            print(
                f"   Episode {ep:2d}/15 (eps={agent.epsilon:.2f}) -> "
                f"Avg Queue: {metrics['avg_queue']:5.2f} | Avg Wait: {metrics['avg_wait']:5.2f}s | Throughput: {metrics['throughput']}"
            )

        agent.save(str(Q_TABLE_PATH))

        write_status(
            "running",
            "Step 3/3: Evaluating trained Q-Learning policy (epsilon = 0.00)...",
            15,
            15,
            training_history,
            fixed_summary,
        )
        print("\n3. Evaluating Trained Q-Learning Controller (epsilon = 0.0)...")
        agent.epsilon = 0.0
        rl_metrics = run_episode(mode="rl", agent=agent, training=False, gui=False, seed=eval_seed)

        print("\n================ PERFORMANCE COMPARISON ================")
        print(f"{'Metric':<25} | {'Fixed-Time':<12} | {'Q-Learning':<12}")
        print("-" * 55)
        print(f"{'Average Queue (cars)':<25} | {fixed_metrics['avg_queue']:<12} | {rl_metrics['avg_queue']:<12}")
        print(f"{'Average Wait Time (s)':<25} | {fixed_metrics['avg_wait']:<12} | {rl_metrics['avg_wait']:<12}")
        print(f"{'Max Wait Time (s)':<25} | {fixed_metrics['max_wait']:<12} | {rl_metrics['max_wait']:<12}")
        print(f"{'Throughput (vehicles)':<25} | {fixed_metrics['throughput']:<12} | {rl_metrics['throughput']:<12}")
        print("========================================================\n")

        RESULTS_PATH.write_text(
            json.dumps(
                {
                    "fixed_time": fixed_metrics,
                    "q_learning": rl_metrics,
                    "training_history": training_history,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        write_status(
            "completed",
            "Training complete. Q-table and benchmark results saved.",
            15,
            15,
            training_history,
            fixed_summary,
        )
        print(f"Saved trained model to {Q_TABLE_PATH} and results to {RESULTS_PATH}.")

        if open_gui_after:
            print("4. Launching SUMO GUI to demonstrate the trained Q-Learning controller...")
            run_episode(mode="rl", agent=agent, training=False, gui=True, seed=eval_seed)

    except Exception as exc:
        write_status("error", f"Training failed: {exc}")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SmartFlow AI Q-Learning Trainer")
    parser.add_argument("--no-gui", action="store_true", help="Skip launching SUMO GUI after training completes")
    parser.add_argument("--reset", action="store_true", help="Clear saved Q-table and results back to blank slate")
    args = parser.parse_args()

    if args.reset:
        reset_artifacts()
    else:
        train_pipeline(open_gui_after=not args.no_gui)
