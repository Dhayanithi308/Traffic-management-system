import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
import logging
from backend.detection import DetectionService

logging.basicConfig(level=logging.INFO)

def run_detection_test():
    print("=" * 60)
    print("        STAGE 2: YOLO VEHICLE DETECTION TEST         ")
    print("=" * 60)

    # Initialize detection service
    service = DetectionService()

    # Create a synthetic 1280x720 frame (blank canvas with simulated roads)
    frame = np.ones((720, 1280, 3), dtype=np.uint8) * 40
    
    # Draw simple road grid
    cv2.rectangle(frame, (500, 0), (780, 720), (70, 70, 70), -1) # Vertical road
    cv2.rectangle(frame, (0, 260), (1280, 460), (70, 70, 70), -1) # Horizontal road

    print("[+] Processing synthetic intersection frame...")
    result = service.process_frame(frame)

    print(f"[+] Total Vehicles Detected: {result['total_vehicles']}")
    print(f"[+] Vehicle Counts by Type: {result['vehicle_counts']}")
    print("\n--- Individual Detections ---")
    for i, det in enumerate(result["detections"], 1):
        print(f"  Vehicle #{i}: {det['class_name']} | Conf: {det['confidence']} | BBox: {det['bbox']} | Center: {det['center']}")

    print("=" * 60)
    print("[OK] Stage 2 Vehicle Detection test completed successfully!")
    print("=" * 60)

if __name__ == "__main__":
    run_detection_test()
