import cv2
import numpy as np
import logging
from typing import List, Dict, Any
from ai.detector import VehicleDetector

logger = logging.getLogger(__name__)

class DetectionService:
    """
    High-level Detection Service for processing video streams, frame arrays,
    and single images.
    """
    def __init__(self):
        self.detector = VehicleDetector()

    def process_frame(self, frame: np.ndarray) -> Dict[str, Any]:
        """
        Processes a single BGR image frame.
        
        Returns:
            Dict containing:
            - 'detections': List of detected vehicle dicts
            - 'vehicle_counts': Dict of counts per class name
            - 'total_vehicles': Total detected vehicles
            - 'annotated_frame': Draw frame with bounding boxes
        """
        if frame is None:
            return {
                "detections": [],
                "vehicle_counts": {},
                "total_vehicles": 0,
                "annotated_frame": None
            }

        detections = self.detector.detect(frame)
        annotated_frame = self.detector.draw_detections(frame, detections)

        # Count vehicle types
        counts = {}
        for det in detections:
            c_name = det["class_name"]
            counts[c_name] = counts.get(c_name, 0) + 1

        return {
            "detections": detections,
            "vehicle_counts": counts,
            "total_vehicles": len(detections),
            "annotated_frame": annotated_frame
        }
