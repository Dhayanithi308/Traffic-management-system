import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import logging
from backend.tracking import TrackingService

logging.basicConfig(level=logging.INFO)

def run_tracking_test():
    print("=" * 60)
    print("        STAGE 3: VEHICLE MULTI-OBJECT TRACKING TEST        ")
    print("=" * 60)

    tracking_service = TrackingService()

    # Simulate vehicle moving across 3 consecutive frames
    frame_detections = [
        # Frame 1
        [
            {"class_name": "Car", "confidence": 0.9, "bbox": [100, 100, 150, 140], "center": (125, 120)},
            {"class_name": "Truck", "confidence": 0.85, "bbox": [500, 300, 580, 360], "center": (540, 330)}
        ],
        # Frame 2 (Vehicles shifted by ~10 pixels)
        [
            {"class_name": "Car", "confidence": 0.92, "bbox": [110, 100, 160, 140], "center": (135, 120)},
            {"class_name": "Truck", "confidence": 0.88, "bbox": [505, 300, 585, 360], "center": (545, 330)}
        ],
        # Frame 3 (Vehicles shifted further)
        [
            {"class_name": "Car", "confidence": 0.95, "bbox": [120, 100, 170, 140], "center": (145, 120)},
            {"class_name": "Truck", "confidence": 0.87, "bbox": [510, 300, 590, 360], "center": (550, 330)}
        ]
    ]

    for frame_idx, detections in enumerate(frame_detections, 1):
        tracked = tracking_service.update_tracks(detections)
        print(f"\n--- Frame {frame_idx} ---")
        for det in tracked:
            print(f"  [Track ID #{det['track_id']}] Type: {det['class_name']} | Center: {det['center']}")

    print("\n" + "=" * 60)
    print("[OK] Stage 3 Multi-Object Tracking test completed successfully!")
    print("=" * 60)

if __name__ == "__main__":
    run_tracking_test()
