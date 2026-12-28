import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import time
import logging
from backend.signal_controller import SignalControllerFSM
from backend.sumo_adapter import SUMOTraCIAdapter

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def run_performance_benchmark(iterations: int = 60):
    print("=" * 65)
    print("  STAGE 13: FIXED-TIME vs AI ADAPTIVE PERFORMANCE BENCHMARK  ")
    print("=" * 65)

    # 1. Benchmark Mode A: Fixed-Time Signal Control
    print("\n[+] Running Benchmark 1: Mode A (Fixed-Time Signal Control)...")
    adapter_fixed = SUMOTraCIAdapter()
    fixed_wait_times = []
    fixed_queue_lengths = []
    fixed_switches = 0
    phase_timer = 0.0
    current_fixed_phase = "NS_GREEN"

    for step in range(iterations):
        metrics = adapter_fixed.get_lane_metrics()
        
        # Accumulate metrics
        avg_wait = sum(d["waiting_time"] for d in metrics.values()) / 4.0
        avg_q = sum(d["queue_length"] for d in metrics.values()) / 4.0
        fixed_wait_times.append(avg_wait)
        fixed_queue_lengths.append(avg_q)

        # Fixed timer switch every 30s
        phase_timer += 1.0
        if phase_timer >= 30.0:
            fixed_switches += 1
            phase_timer = 0.0
            current_fixed_phase = "EW_GREEN" if current_fixed_phase == "NS_GREEN" else "NS_GREEN"

        adapter_fixed.step()

    # 2. Benchmark Mode B: AI Adaptive Signal Control
    print("\n[+] Running Benchmark 2: Mode B (AI Adaptive Signal Control)...")
    adapter_ai = SUMOTraCIAdapter()
    fsm = SignalControllerFSM()
    ai_wait_times = []
    ai_queue_lengths = []
    ai_switches = 0
    prev_state = "NS_GREEN"

    for step in range(iterations):
        metrics = adapter_ai.get_lane_metrics()
        
        # Accumulate metrics
        avg_wait = sum(d["waiting_time"] for d in metrics.values()) / 4.0
        avg_q = sum(d["queue_length"] for d in metrics.values()) / 4.0
        ai_wait_times.append(avg_wait)
        ai_queue_lengths.append(avg_q)

        sig_res = fsm.update_phase(metrics, dt=1.0)
        if sig_res["current_state"] != prev_state:
            ai_switches += 1
            prev_state = sig_res["current_state"]

        adapter_ai.step()

    # Calculate summary statistics
    mode_a_avg_wait = round(sum(fixed_wait_times) / len(fixed_wait_times), 1)
    mode_a_avg_queue = round(sum(fixed_queue_lengths) / len(fixed_queue_lengths), 1)

    mode_b_avg_wait = round(sum(ai_wait_times) / len(ai_wait_times), 1)
    mode_b_avg_queue = round(sum(ai_queue_lengths) / len(ai_queue_lengths), 1)

    delay_reduction_pct = round(((mode_a_avg_wait - mode_b_avg_wait) / max(1.0, mode_a_avg_wait)) * 100.0, 1)

    print("\n" + "=" * 65)
    print("                   BENCHMARK RESULTS SUMMARY                   ")
    print("=" * 65)
    print(f" Performance Metric          | Mode A (Fixed) | Mode B (AI)  | Improvement ")
    print(f"-----------------------------+----------------+--------------+-------------")
    print(f" Avg Waiting Time (sec)      | {mode_a_avg_wait:<14} | {mode_b_avg_wait:<12} | -{delay_reduction_pct}% ")
    print(f" Avg Queue Length (vehicles) | {mode_a_avg_queue:<14} | {mode_b_avg_queue:<12} | {mode_a_avg_queue - mode_b_avg_queue:.1f} veh ")
    print(f" Total Phase Switches        | {fixed_switches:<14} | {ai_switches:<12} | Dynamic ")
    print("=" * 65)

if __name__ == "__main__":
    run_performance_benchmark()
