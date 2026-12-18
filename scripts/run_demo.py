import sys
import time
from pathlib import Path
import traci
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.paths import CLASSIC_SUMOCFG, Q_TABLE_PATH
from src.q_learning_agent import QLearningAgent

INBOUND_EDGES = ["N2C", "S2C", "E2C", "W2C"]
MIN_GREEN = 10
MAX_GREEN = 50
YELLOW_TIME = 3
DECISION_INTERVAL = 5
FIXED_GREEN_TIME = 30
SIM_STEPS = 700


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


def launch_gui_demo(mode="rl"):
    agent = QLearningAgent(epsilon=0.0)
    q_table_path = Q_TABLE_PATH
    if q_table_path.exists():
        agent.load(str(q_table_path))

    traci.start(["sumo-gui", "-c", "str(CLASSIC_SUMOCFG)", "--start", "--no-warnings", "--random"])
    setup_four_phase_signal()

    current_green = 0
    phase_timer = 0
    step = 0

    def advance_step():
        nonlocal step, phase_timer
        traci.simulationStep()
        time.sleep(0.05)
        step += 1
        phase_timer += 1

    try:
        while step < SIM_STEPS:
            if mode == "fixed":
                advance_step()
                if phase_timer >= FIXED_GREEN_TIME and step < SIM_STEPS:
                    traci.trafficlight.setPhase("C", 1 if current_green == 0 else 3)
                    for _ in range(YELLOW_TIME):
                        if step < SIM_STEPS:
                            advance_step()
                    current_green = 1 - current_green
                    traci.trafficlight.setPhase("C", 0 if current_green == 0 else 2)
                    phase_timer = 0
            else:
                if phase_timer >= MIN_GREEN and (phase_timer - MIN_GREEN) % DECISION_INTERVAL == 0:
                    state = get_state(current_green)
                    action = agent.choose_action(state)
                    if phase_timer >= MAX_GREEN:
                        action = 1 - current_green

                    if action != current_green:
                        traci.trafficlight.setPhase("C", 1 if current_green == 0 else 3)
                        for _ in range(YELLOW_TIME):
                            if step < SIM_STEPS:
                                advance_step()
                        current_green = action
                        traci.trafficlight.setPhase("C", 0 if current_green == 0 else 2)
                        phase_timer = 0

                if step < SIM_STEPS:
                    advance_step()
    except traci.exceptions.FatalTraCIError:
        pass
    finally:
        try:
            traci.close()
        except Exception:
            pass


if __name__ == "__main__":
    selected_mode = sys.argv[1] if len(sys.argv) > 1 else "rl"
    launch_gui_demo(selected_mode)

