import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import logging
from backend.lane_analysis import LaneAnalyzer

logging.basicConfig(level=logging.INFO)

def run_lane_analysis_test():
    print("=" * 60)
    print("     STAGES 4-6: LANE MAPPING, DENSITY & QUEUE TEST      ")
    print("=" * 60)

    analyzer = LaneAnalyzer()

    # Simulated tracked vehicles across 4 approaches
    tracked_vehicles = [
        # North approach
        {"track_id": 1, "class_name": "Car", "center": (640, 180), "bbox": [610, 160, 670, 200]},
        {"track_id": 2, "class_name": "Bus", "center": (600, 220), "bbox": [570, 190, 630, 250]},
        
        # East approach (Heavy traffic!)
        {"track_id": 3, "class_name": "Car", "center": (900, 350), "bbox": [870, 330, 930, 370]},
        {"track_id": 4, "class_name": "Truck", "center": (950, 360), "bbox": [910, 330, 990, 390]},
        {"track_id": 5, "class_name": "Car", "center": (1000, 340), "bbox": [970, 320, 1030, 360]},
        {"track_id": 6, "class_name": "Motorcycle", "center": (1050, 350), "bbox": [1030, 335, 1070, 365]},

        # West approach
        {"track_id": 7, "class_name": "Car", "center": (250, 350), "bbox": [220, 330, 280, 370]}
    ]

    print("[+] Analyzing frame traffic for North, South, East, and West...")
    metrics = analyzer.analyze_frame_traffic(tracked_vehicles, dt_seconds=1.0)

    for approach, data in metrics.items():
        print(f"\n--- Approach: {approach.upper()} ---")
        print(f"  Vehicle Count:   {data['vehicle_count']}")
        print(f"  Density:         {data['vehicle_density']}")
        print(f"  Queue Length:    {data['queue_length']}")
        print(f"  Waiting Time:    {data['waiting_time']} sec")
        print(f"  Traffic Score:   {data['traffic_score']} / 100.0")
        print(f"  Vehicle Types:   {data['type_distribution']}")

    print("\n" + "=" * 60)
    print("[OK] Stages 4-6 Lane Analysis & Score test completed!")
    print("=" * 60)

if __name__ == "__main__":
    run_lane_analysis_test()
