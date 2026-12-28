import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import time
import logging
from backend.signal_controller import SignalControllerFSM

logging.basicConfig(level=logging.INFO)

def run_signal_test():
    print("=" * 60)
    print("       STAGE 7: ADAPTIVE TRAFFIC SIGNAL FSM TEST        ")
    print("=" * 60)

    fsm = SignalControllerFSM()
    
    # Simulate high traffic on East & West approaches
    lane_data = {
        "North": {"traffic_score": 15.0},
        "South": {"traffic_score": 10.0},
        "East":  {"traffic_score": 85.0},  # Heavy traffic!
        "West":  {"traffic_score": 75.0}   # Heavy traffic!
    }

    print("[+] Starting FSM initial state: NS_GREEN")
    print(f"[+] Initial Signals: {fsm.get_signal_colors_per_approach()}")

    # Fast forward time simulation
    print("\n--- Simulating 12 seconds with Heavy East/West traffic ---")
    for sec in range(1, 13):
        res = fsm.update_phase(lane_data, dt=1.0)
        print(f"  Sec {sec:02d}: State={res['current_state']:<12} | Signals: {res['signals']} | Rem: {res['remaining_time']}s")

    print("\n" + "=" * 60)
    print("[OK] Stage 7 Adaptive Signal FSM test completed successfully!")
    print("=" * 60)

if __name__ == "__main__":
    run_signal_test()
